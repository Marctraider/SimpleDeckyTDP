"""Tests for CachyOS scx_loader-backed scheduler control."""

import importlib.util
import os
import sys
import unittest
from unittest.mock import patch


ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
PY_MODULES = os.path.join(ROOT, "py_modules")
if PY_MODULES not in sys.path:
  sys.path.insert(0, PY_MODULES)

import sched_ext


def scheduler_info(**overrides):
  info = {
    "available": True,
    "error": None,
    "supportedSchedulers": ["scx_lavd", "scx_bpfland"],
    "schedulerModes": {
      "scx_lavd": [0, 1, 2, 3, 4],
      "scx_bpfland": [0, 1, 2, 3, 4],
    },
    "currentScheduler": "scx_lavd",
    "currentMode": 1,
    "currentModeLabel": "Gaming",
    "defaultScheduler": "scx_lavd",
    "defaultMode": 0,
    "defaultModeLabel": "Auto",
    "kernelState": "enabled",
    "kernelScheduler": "scx_lavd",
    "kernelEnabled": True,
    "kernelMatchesLoader": True,
    "lastApplyError": None,
  }
  info.update(overrides)
  return info


class ScxLoaderTests(unittest.TestCase):
  def setUp(self):
    sched_ext._last_error = None
    sched_ext._last_requested_target = None
    sched_ext._last_requested_at = 0.0
    with sched_ext._cache_lock:
      sched_ext._catalog_cache.update({
        "expires_at": 0.0,
        "schedulers": None,
        "modes": {},
      })

  def test_busctl_uses_system_bus_and_returns_stdout(self):
    completed = type("Completed", (), {
      "returncode": 0,
      "stdout": "s \"scx_lavd\"\n",
      "stderr": "",
    })()
    with patch.object(sched_ext.subprocess, "run", return_value=completed) as run:
      output = sched_ext._run_busctl(["get-property", "org.scx.Loader"])

    self.assertEqual(output, 's "scx_lavd"')
    self.assertEqual(run.call_args.args[0][:2], ["busctl", "--system"])
    self.assertTrue(run.call_args.kwargs["check"] is False)
    self.assertEqual(run.call_args.kwargs["timeout"], sched_ext.BUSCTL_TIMEOUT_SECONDS)

  def test_busctl_reports_service_errors(self):
    completed = type("Completed", (), {
      "returncode": 1,
      "stdout": "",
      "stderr": "The name org.scx.Loader was not provided",
    })()
    with patch.object(sched_ext.subprocess, "run", return_value=completed):
      with self.assertRaisesRegex(RuntimeError, "org.scx.Loader"):
        sched_ext._run_busctl(["get-property"])

  def test_catalog_reads_supported_schedulers_and_configured_modes(self):
    responses = iter([
      'as 2 "scx_lavd" "scx_bpfland"',
      "au 5 0 1 2 3 4",
      "au 2 0 1",
    ])
    with patch.object(
      sched_ext, "_run_busctl", side_effect=lambda _args: next(responses)
    ):
      schedulers, modes = sched_ext._get_catalog(force_refresh=True)

    self.assertEqual(schedulers, ["scx_lavd", "scx_bpfland"])
    self.assertEqual(modes["scx_lavd"], [0, 1, 2, 3, 4])
    self.assertEqual(modes["scx_bpfland"], [0, 1])

  def test_info_combines_loader_and_kernel_status(self):
    with patch.object(
      sched_ext, "_get_catalog",
      return_value=(["scx_lavd"], {"scx_lavd": [0, 1, 2, 3, 4]}),
    ), patch.object(
      sched_ext, "_get_property",
      side_effect=lambda name: {
        "CurrentScheduler": "scx_lavd",
        "DefaultScheduler": "scx_lavd",
      }[name],
    ), patch.object(
      sched_ext, "_get_uint_property",
      side_effect=lambda name: {
        "SchedulerMode": 1,
        "DefaultMode": 0,
      }[name],
    ), patch.object(
      sched_ext, "_read_sysfs",
      side_effect=lambda path: {
        "/sys/kernel/sched_ext/state": "enabled",
        "/sys/kernel/sched_ext/root/ops": "scx_lavd",
      }[path],
    ):
      info = sched_ext.get_info()

    self.assertTrue(info["available"])
    self.assertTrue(info["kernelMatchesLoader"])
    self.assertEqual(info["currentModeLabel"], "Gaming")
    self.assertEqual(info["kernelScheduler"], "scx_lavd")

  def test_info_reports_missing_scx_loader_without_throwing(self):
    with patch.object(sched_ext, "_get_catalog", side_effect=RuntimeError("service missing")):
      with patch.object(sched_ext, "_read_sysfs", return_value="disabled"):
        info = sched_ext.get_info()

    self.assertFalse(info["available"])
    self.assertIn("service missing", info["error"])

  def test_already_applied_profile_does_not_restart_scheduler(self):
    with patch.object(sched_ext, "get_info", return_value=scheduler_info()), patch.object(
      sched_ext, "_switch_scheduler"
    ) as switch, patch.object(sched_ext, "_stop_scheduler") as stop:
      result = sched_ext.apply_profile({"scheduler": "scx_lavd", "mode": 1})

    self.assertTrue(result["success"])
    self.assertFalse(result["changed"])
    switch.assert_not_called()
    stop.assert_not_called()

  def test_custom_profile_switches_scheduler_using_selected_mode(self):
    info = scheduler_info(
      currentScheduler="scx_bpfland",
      currentMode=0,
      kernelScheduler="scx_bpfland",
    )
    with patch.object(sched_ext, "get_info", return_value=info), patch.object(
      sched_ext, "_switch_scheduler"
    ) as switch:
      result = sched_ext.apply_profile({"scheduler": "scx_lavd", "mode": 3})

    self.assertTrue(result["success"])
    self.assertTrue(result["changed"])
    switch.assert_called_once_with("scx_lavd", 3)

  def test_rejects_scheduler_mode_not_configured_by_scx_loader(self):
    info = scheduler_info(
      schedulerModes={"scx_lavd": [0, 1], "scx_bpfland": [0, 1]}
    )
    with patch.object(sched_ext, "get_info", return_value=info), patch.object(
      sched_ext, "_switch_scheduler"
    ) as switch:
      with self.assertRaisesRegex(ValueError, "not configured"):
        sched_ext.apply_profile({"scheduler": "scx_lavd", "mode": 4})

    switch.assert_not_called()

  def test_system_profile_restores_loader_default(self):
    info = scheduler_info(
      currentScheduler="scx_bpfland",
      currentMode=1,
      kernelScheduler="scx_bpfland",
    )
    with patch.object(sched_ext, "get_info", return_value=info), patch.object(
      sched_ext, "_switch_scheduler"
    ) as switch:
      result = sched_ext.apply_profile({"scheduler": "system", "mode": 0})

    self.assertTrue(result["success"])
    switch.assert_called_once_with("scx_lavd", 0)

  def test_system_profile_stops_loader_scheduler_when_no_default_exists(self):
    info = scheduler_info(
      currentScheduler="scx_lavd",
      currentMode=1,
      defaultScheduler="unknown",
      kernelScheduler="scx_lavd",
    )
    with patch.object(sched_ext, "get_info", return_value=info), patch.object(
      sched_ext, "_stop_scheduler"
    ) as stop:
      result = sched_ext.apply_profile({"scheduler": "system", "mode": 0})

    self.assertTrue(result["success"])
    stop.assert_called_once_with()

  def test_refuses_to_stop_scheduler_not_managed_by_loader(self):
    info = scheduler_info(
      currentScheduler="unknown",
      defaultScheduler="unknown",
      kernelScheduler="scx_lavd",
      kernelMatchesLoader=False,
    )
    with patch.object(sched_ext, "get_info", return_value=info), patch.object(
      sched_ext, "_stop_scheduler"
    ) as stop:
      with self.assertRaisesRegex(RuntimeError, "outside scx_loader"):
        sched_ext.apply_profile({"scheduler": "system", "mode": 0})

    stop.assert_not_called()


if __name__ == "__main__":
  unittest.main()
