"""Focused regression tests for Auto TDP's controller and safety paths."""

import importlib
import os
import sys
import tempfile
import types
import unittest
from unittest.mock import Mock, patch


ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
PY_MODULES = os.path.join(ROOT, "py_modules")
if PY_MODULES not in sys.path:
  sys.path.insert(0, PY_MODULES)


def install_stub(name, **attributes):
  module = types.ModuleType(name)
  for key, value in attributes.items():
    setattr(module, key, value)
  sys.modules[name] = module
  return module


class Logger:
  def __init__(self):
    self.info = Mock()
    self.warning = Mock()
    self.error = Mock()


decky_plugin = install_stub("decky_plugin", logger=Logger())
advanced_options = install_stub(
  "advanced_options",
  tdp_control_enabled=lambda: True,
)
cpu_utils = install_stub("cpu_utils", set_tdp=Mock(return_value=True))
device_utils = install_stub("device_utils", is_legion_go_2=lambda: True)
mangohud = install_stub(
  "mangohud",
  set_logging=Mock(return_value=1),
  get_control_sockets=Mock(return_value=[]),
  send_logging_command=Mock(return_value=True),
  find_latest_log=Mock(return_value=None),
)
plugin_settings = install_stub(
  "plugin_settings",
  get_saved_settings=lambda: {"minTdp": 5},
)

devices = types.ModuleType("devices")
devices.__path__ = []
lenovo = install_stub(
  "devices.lenovo",
  STAPM_SUFFIX="ppt_pl1_spl",
  supports_wmi_tdp=lambda: True,
  get_tdp_limit=lambda suffix: (5, 35),
  get_tdp_increment=lambda suffix: 1,
  read_current_tdp_values=lambda: {"spl": 15, "sppt": 17, "fppt": 19},
  set_tdp=Mock(return_value=True),
)
devices.lenovo = lenovo
sys.modules["devices"] = devices

sys.modules.pop("auto_tdp", None)
auto_tdp = importlib.import_module("auto_tdp")


class AutoTdpControllerTests(unittest.TestCase):
  def setUp(self):
    cpu_utils.set_tdp.reset_mock()
    cpu_utils.set_tdp.return_value = True
    decky_plugin.logger.info.reset_mock()
    decky_plugin.logger.warning.reset_mock()
    decky_plugin.logger.error.reset_mock()

  def test_controller_quantizes_to_firmware_increment(self):
    one_watt = auto_tdp.HandheldCompanionStyleController(5, 20, 60, 1)
    two_watt = auto_tdp.HandheldCompanionStyleController(5, 20, 60, 2)

    self.assertEqual(one_watt._quantize(16.4), 16)
    self.assertEqual(two_watt._quantize(16.4), 17)
    self.assertEqual(two_watt._quantize(5), 5)
    self.assertEqual(two_watt._quantize(20), 19)

  def test_none_from_tdp_setter_is_a_failure(self):
    service = auto_tdp.AutoTdpControllerService()
    service.sppt_offset = 2
    service.fppt_offset = 4
    cpu_utils.set_tdp.return_value = None

    result = service._apply_spl_locked(10, force=True)

    self.assertIs(result, False)
    self.assertEqual(service.failure_count, 1)
    self.assertIsNone(service.last_applied_spl)

  def test_controller_tracks_firmware_spl_readback(self):
    service = auto_tdp.AutoTdpControllerService()
    service.sppt_offset = 2
    service.fppt_offset = 4
    service.controller = auto_tdp.HandheldCompanionStyleController(5, 20, 60)

    result = service._apply_spl_locked(16, force=True)

    self.assertIs(result, True)
    self.assertEqual(service.last_applied_spl, 15)
    self.assertEqual(service.controller.spl, 15.0)


  def test_cooldown_queues_latest_value_and_flushes_when_ready(self):
    service = auto_tdp.AutoTdpControllerService()
    service.enabled = True
    service.sppt_offset = 2
    service.fppt_offset = 4
    service.last_write_at = 100.0

    with patch.object(auto_tdp.time, "monotonic", return_value=100.5):
      result = service._apply_spl_locked(15, force=True)

    self.assertIsNone(result)
    self.assertEqual(service.pending_spl, 15)
    cpu_utils.set_tdp.assert_not_called()

    with patch.object(auto_tdp.time, "monotonic", return_value=101.02):
      service._flush_pending_write_locked()

    cpu_utils.set_tdp.assert_called_once_with(15, 17, 19)
    self.assertIsNone(service.pending_spl)
    self.assertEqual(service.last_applied_spl, 15)

  def test_absent_mangohud_socket_does_not_disable_profile_ownership(self):
    service = auto_tdp.AutoTdpControllerService()
    service.enabled = True
    service.owns_profile = True
    service.session_started_monotonic = 10.0

    service._handle_telemetry_health_locked(31.0)

    self.assertTrue(service.enabled)
    self.assertTrue(service.owns_profile)
    decky_plugin.logger.warning.assert_called_once()

  def test_initial_profile_spl_obeys_firmware_increment(self):
    service = auto_tdp.AutoTdpControllerService()
    service._supported_minimum = Mock(return_value=(5, 35, 2))
    service._apply_spl_locked = Mock(return_value=True)

    configured = service.configure(
      {
        "tdp": 20,
        "spptOffset": 3,
        "fpptOffset": 6,
        "autoTdpEnabled": True,
        "autoTdpTargetFps": 60,
      },
      "step-profile",
    )

    self.assertTrue(configured)
    service._apply_spl_locked.assert_called_once_with(19, force=True)
    self.assertEqual(service.last_control_at > 0, True)

  def test_new_configuration_resets_logging_restart_guard(self):
    service = auto_tdp.AutoTdpControllerService()
    service.logging_restart_attempted = True
    service._supported_minimum = Mock(return_value=(5, 35, 1))
    service._apply_spl_locked = Mock(return_value=True)

    configured = service.configure(
      {
        "tdp": 20,
        "spptOffset": 3,
        "fpptOffset": 6,
        "autoTdpEnabled": True,
        "autoTdpTargetFps": 60,
      },
      "test-profile",
    )

    self.assertTrue(configured)
    self.assertFalse(service.logging_restart_attempted)
    self.assertTrue(service.owns_profile)
    self.assertIsNotNone(service.session_started_monotonic)

  def test_telemetry_fallback_retains_profile_ownership(self):
    service = auto_tdp.AutoTdpControllerService()
    service.enabled = True
    service.owns_profile = True
    service.profile = {"tdp": 20, "autoTdpEnabled": True}
    service.signature = ("profile", True, 20, 0, 0, 60)
    service._restore_profile_locked = Mock()

    service._restore_profile_after_failure_locked("missing telemetry")

    self.assertFalse(service.enabled)
    self.assertTrue(service.owns_profile)
    self.assertEqual(
      service.signature,
      ("profile", True, 20, 0, 0, 60),
    )
    self.assertEqual(service.telemetry_failure_reason, "missing telemetry")
    service._restore_profile_locked.assert_called_once()

  def test_csv_tail_reads_fps_and_frametime(self):
    tail = auto_tdp.MangoHudCsvTail()
    with tempfile.NamedTemporaryFile(mode="wb", delete=False) as stream:
      stream.write(b"fps,frametime\n59.5,16.8\n")
      path = stream.name

    try:
      samples = tail.read_new(path)
      self.assertEqual(len(samples), 1)
      self.assertAlmostEqual(samples[0].fps, 59.5)
      self.assertAlmostEqual(samples[0].frametime_ms, 16.8)
      self.assertEqual(tail.read_new(path), [])
    finally:
      os.unlink(path)


if __name__ == "__main__":
  unittest.main()
