"""Focused regression tests for Auto TDP's controller and safety paths."""

import importlib
import importlib.util
import os
import sys
import tempfile
import time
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
cpu_utils = install_stub(
  "cpu_utils",
  set_tdp=Mock(return_value={"spl": 20, "sppt": 23, "fppt": 26}),
)
device_utils = install_stub("device_utils", is_legion_go_2=lambda: True)
mangohud = install_stub(
  "mangohud",
  set_logging=Mock(return_value=1),
  enable_mangoapp_logging=Mock(return_value=None),
  disable_mangoapp_logging=Mock(return_value=True),
  get_log_directory=Mock(return_value="/tmp/auto-tdp-logs"),
  cleanup_logs=Mock(return_value=0),
  get_control_sockets=Mock(return_value=[]),
  send_logging_command=Mock(return_value=True),
  find_latest_log=Mock(return_value=None),
)
ryzenadj = install_stub(
  "ryzenadj",
  get_ryzenadj_path=Mock(return_value=None),
  set_tdp_limits_mw=Mock(return_value=True),
)
plugin_settings = install_stub(
  "plugin_settings",
  get_saved_settings=lambda: {"minTdp": 5},
  get_nested_setting=lambda key: False,
)
ryzenadj = install_stub(
  "ryzenadj",
  get_ryzenadj_path=Mock(return_value=None),
  set_tdp_limits_mw=Mock(return_value=True),
)

devices = types.ModuleType("devices")
devices.__path__ = []
lenovo = install_stub(
  "devices.lenovo",
  STAPM_SUFFIX="ppt_pl1_spl",
  SLOW_SUFFIX="ppt_pl2_sppt",
  FAST_SUFFIX="ppt_pl3_fppt",
  supports_wmi_tdp=lambda: True,
  get_tdp_limit=lambda suffix: (5, 35),
  get_tdp_increment=lambda suffix: 1,
  read_current_tdp_values=Mock(
    return_value={"spl": 20, "sppt": 23, "fppt": 26}
  ),
  set_tdp=Mock(return_value=True),
)
devices.lenovo = lenovo
sys.modules["devices"] = devices

sys.modules.pop("auto_tdp", None)
auto_tdp = importlib.import_module("auto_tdp")


class AutoTdpControllerTests(unittest.TestCase):
  def setUp(self):
    cpu_utils.set_tdp.reset_mock()
    cpu_utils.set_tdp.return_value = {
      "spl": 20, "sppt": 23, "fppt": 26
    }
    ryzenadj.get_ryzenadj_path.reset_mock()
    ryzenadj.get_ryzenadj_path.return_value = None
    ryzenadj.set_tdp_limits_mw.reset_mock()
    ryzenadj.set_tdp_limits_mw.return_value = True
    lenovo.read_current_tdp_values.reset_mock()
    lenovo.read_current_tdp_values.return_value = {
      "spl": 20,
      "sppt": 23,
      "fppt": 26,
    }
    decky_plugin.logger.info.reset_mock()
    decky_plugin.logger.warning.reset_mock()
    decky_plugin.logger.error.reset_mock()

  def test_supported_minimum_includes_user_selected_device_minimum(self):
    service = auto_tdp.AutoTdpControllerService()

    with patch.object(
      auto_tdp,
      "get_saved_settings",
      return_value={"minTdp": 12},
    ):
      minimum, firmware_maximum, increment, _ranges = (
        service._supported_minimum()
      )

    self.assertEqual(minimum, 12)
    self.assertEqual(firmware_maximum, 35)
    self.assertEqual(increment, 1)

    controller = auto_tdp.HandheldCompanionStyleController(
      minimum, 20, 60, increment
    )
    self.assertEqual(controller._quantize(5), 12)

  def test_supported_maximum_respects_user_device_ceiling(self):
    service = auto_tdp.AutoTdpControllerService()

    with patch.object(
      auto_tdp,
      "get_saved_settings",
      return_value={"minTdp": 8, "maxTdp": 18},
    ):
      minimum, maximum, increment, _ranges = service._supported_minimum()

    self.assertEqual(minimum, 8)
    self.assertEqual(maximum, 18)
    self.assertEqual(increment, 1)


  def test_discover_logging_uses_gamescope_mangoapp_config(self):
    service = auto_tdp.AutoTdpControllerService()
    mangohud.enable_mangoapp_logging.reset_mock()
    mangohud.enable_mangoapp_logging.return_value = "/tmp/mangohud.123"

    with patch.object(auto_tdp.time, "time", return_value=100.0):
      service._discover_logging_locked(10.0)

    mangohud.enable_mangoapp_logging.assert_called_once_with(
      "/tmp/auto-tdp-logs",
      auto_tdp.MANGOAPP_LOG_INTERVAL_MS,
    )
    self.assertEqual(service.mangoapp_config_path, "/tmp/mangohud.123")
    self.assertEqual(service.logging_started_at, 100.0)
    self.assertEqual(service.logging_started_monotonic, 10.0)

  def test_logging_discovery_is_throttled_independently_of_csv_ingestion(self):
    service = auto_tdp.AutoTdpControllerService()
    mangohud.enable_mangoapp_logging.reset_mock()
    mangohud.find_latest_log.reset_mock()
    mangohud.enable_mangoapp_logging.return_value = "/tmp/mangohud.123"
    mangohud.find_latest_log.return_value = "/tmp/auto.csv"

    service._discover_logging_locked(10.0)
    self.assertEqual(mangohud.enable_mangoapp_logging.call_count, 1)
    self.assertEqual(mangohud.find_latest_log.call_count, 1)

    # The worker may still wake at 115 ms to ingest CSV samples, but neither
    # directory/process discovery operation should run on every wakeup.
    service._discover_logging_locked(10.5)
    self.assertEqual(mangohud.enable_mangoapp_logging.call_count, 1)
    self.assertEqual(mangohud.find_latest_log.call_count, 1)

    service._discover_logging_locked(12.0)
    self.assertEqual(mangohud.enable_mangoapp_logging.call_count, 2)
    self.assertEqual(mangohud.find_latest_log.call_count, 2)

  def test_discover_logging_preserves_csv_tail_when_same_file_returns(self):
    service = auto_tdp.AutoTdpControllerService()
    service.mangoapp_config_path = "/tmp/mangohud.123"
    service.logging_started_at = 100.0
    service.logging_started_monotonic = 10.0
    service.log_path = None
    from pathlib import Path
    service.csv_tail.path = Path("/tmp/auto.csv")
    service.csv_tail.offset = 128
    mangohud.enable_mangoapp_logging.return_value = "/tmp/mangohud.123"
    mangohud.find_latest_log.return_value = "/tmp/auto.csv"

    service._discover_logging_locked(11.1)

    self.assertEqual(service.log_path, "/tmp/auto.csv")
    self.assertEqual(str(service.csv_tail.path), "/tmp/auto.csv")
    self.assertEqual(service.csv_tail.offset, 128)

  def test_reading_fps_samples_rearms_logging_recovery(self):
    service = auto_tdp.AutoTdpControllerService()
    service.log_path = "unused.csv"
    service.logging_restart_attempted = True
    service.csv_tail.read_new = Mock(
      return_value=[auto_tdp.MangoHudSample(60)]
    )

    service._read_samples_locked(10.0)

    self.assertFalse(service.logging_restart_attempted)
    self.assertEqual(len(service.pending_samples), 1)
    self.assertEqual(service.last_sample_at, 10.0)

  def test_controller_supports_firmware_and_milliwatt_steps(self):
    one_watt = auto_tdp.HandheldCompanionStyleController(5, 20, 60, 1)
    two_watt = auto_tdp.HandheldCompanionStyleController(5, 20, 60, 2)
    one_tenth = auto_tdp.HandheldCompanionStyleController(5, 20, 60, 0.1)

    self.assertEqual(one_watt._quantize(16.4), 16)
    self.assertEqual(two_watt._quantize(16.4), 17)
    self.assertEqual(two_watt._quantize(5), 5)
    self.assertEqual(two_watt._quantize(20), 19)
    self.assertEqual(one_tenth._quantize(16.44), 16.4)
    self.assertEqual(one_tenth._quantize(16.46), 16.5)

  def test_controller_retains_fractional_adjustments_between_hardware_steps(self):
    controller = auto_tdp.HandheldCompanionStyleController(5, 25, 60, 0.1)
    controller.first_sample = False
    controller.previous_fps = 65
    controller.spl = 25.0

    result = controller.update(65)

    expected = 25.0 + ((60.0 - 65.0) * 25.0 / 65.0 * 0.9)
    self.assertAlmostEqual(result, expected)
    self.assertAlmostEqual(controller._quantize(result), 23.3)
    self.assertNotEqual(result, controller._quantize(result))

  def test_derivative_damper_contributes_to_full_downward_correction(self):
    controller = auto_tdp.HandheldCompanionStyleController(5, 25, 60, 0.1)
    controller.first_sample = False
    controller.previous_fps = 5
    controller.spl = 25.0

    result = controller.update(65)

    self.assertAlmostEqual(
      result,
      25.0
      + (-5.0 * 25.0 / 65.0 * 0.9)
      + (25.0 / 65.0 * -0.1 * ((65.0 - 5.0) / 1.01)),
    )

  def test_unchanged_setpoint_uses_mangoapp_sampling_cadence(self):
    service = auto_tdp.AutoTdpControllerService()
    service.controller = Mock(spl=20.0, update=Mock(return_value=20.0))
    service.pending_samples = [auto_tdp.MangoHudSample(60)]
    service._apply_spl_locked = Mock()

    service._process_samples_locked(auto_tdp.CONTROL_INTERVAL_SECONDS)

    self.assertEqual(
      service.control_interval_seconds,
      auto_tdp.FAST_CONTROL_INTERVAL_SECONDS,
    )
    self.assertEqual(auto_tdp.MANGOAPP_LOG_INTERVAL_MS, 115)
    self.assertEqual(auto_tdp.TELEMETRY_POLL_SECONDS, 0.115)
    service._apply_spl_locked.assert_called_once_with(20.0)

  def test_small_internal_change_uses_handheld_companion_write_cadence(self):
    service = auto_tdp.AutoTdpControllerService()
    service.controller = Mock(spl=20.0, update=Mock(return_value=20.01))
    service.spl_increment = 0.1
    service.pending_samples = [auto_tdp.MangoHudSample(60)]
    service._apply_spl_locked = Mock()

    service._process_samples_locked(auto_tdp.CONTROL_INTERVAL_SECONDS)

    self.assertEqual(
      service.control_interval_seconds,
      auto_tdp.CONTROL_INTERVAL_SECONDS,
    )
    service._apply_spl_locked.assert_called_once_with(20.01)

  def test_changed_setpoint_uses_handheld_companion_write_cadence(self):
    service = auto_tdp.AutoTdpControllerService()
    service.controller = Mock(spl=20.0, update=Mock(return_value=19.0))
    service.pending_samples = [auto_tdp.MangoHudSample(65)]
    service._apply_spl_locked = Mock()

    service._process_samples_locked(auto_tdp.CONTROL_INTERVAL_SECONDS)

    self.assertEqual(
      service.control_interval_seconds,
      auto_tdp.CONTROL_INTERVAL_SECONDS,
    )
    service._apply_spl_locked.assert_called_once_with(19.0)

  def test_controller_recovers_much_faster_when_fps_drops(self):
    controller = auto_tdp.HandheldCompanionStyleController(5, 25, 60, 0.1)
    controller.first_sample = False
    controller.previous_fps = 20
    controller.spl = 20.0

    result = controller.update(20)

    self.assertGreater(result - 20.0, 1.0)
    self.assertEqual(result, 25.0)

  def test_five_fps_minimum_clamps_sub_five_fps_telemetry(self):
    controller = auto_tdp.HandheldCompanionStyleController(5, 25, 5, 0.1)
    controller.first_sample = False
    controller.previous_fps = 5
    controller.spl = 20.0

    result = controller.update(2)

    self.assertEqual(controller.previous_fps, 5.0)
    self.assertEqual(result, 20.0)

    # Even zero/negative inputs are clamped to HC's 5 FPS calculation floor.
    controller.update(0)
    self.assertEqual(controller.previous_fps, 5.0)

  def test_controller_rejects_target_below_five_fps(self):
    with self.assertRaises(ValueError):
      auto_tdp.HandheldCompanionStyleController(5, 25, 4, 0.1)

  def test_profile_target_below_five_is_rejected(self):
    service = auto_tdp.AutoTdpControllerService()

    with self.assertRaises(ValueError):
      service._profile_values({
        "tdp": 20,
        "autoTdpTargetFps": 3,
      })

  def test_milliwatt_limits_preserve_profile_boost_offsets(self):
    ranges = {
      "spl": (5, 35),
      "sppt": (5, 37),
      "fppt": (5, 45),
    }

    limits = auto_tdp.profile_power_limits_mw(24.9, 5, 10, ranges)

    self.assertEqual(limits, (24900, 29900, 34900))

  def test_none_from_wmi_tdp_setter_is_a_failure(self):
    service = auto_tdp.AutoTdpControllerService()
    service.sppt_offset = 2
    service.fppt_offset = 4
    cpu_utils.set_tdp.return_value = None

    result = service._apply_spl_locked(10, force=True)

    self.assertIs(result, False)
    self.assertEqual(service.failure_count, 1)
    self.assertIsNone(service.last_applied_spl)

  def test_hardware_readback_does_not_overwrite_internal_controller_setpoint(self):
    service = auto_tdp.AutoTdpControllerService()
    service.sppt_offset = 2
    service.fppt_offset = 4
    service.controller = auto_tdp.HandheldCompanionStyleController(5, 20, 60)
    cpu_utils.set_tdp.return_value = {
      "spl": 15, "sppt": 17, "fppt": 19
    }

    result = service._apply_spl_locked(16, force=True)

    self.assertIs(result, True)
    self.assertEqual(service.last_applied_spl, 15.0)
    self.assertEqual(service.controller.spl, 20.0)
    lenovo.read_current_tdp_values.assert_not_called()

  def test_ryzenadj_backend_writes_milliwatts(self):
    service = auto_tdp.AutoTdpControllerService()
    service.write_backend = "ryzenadj_mw"
    service.firmware_ranges = {
      "spl": (5, 35),
      "sppt": (5, 37),
      "fppt": (5, 45),
    }
    service.sppt_offset = 5
    service.fppt_offset = 10
    service.controller = auto_tdp.HandheldCompanionStyleController(
      5, 35, 60, 0.1
    )

    result = service._apply_spl_locked(24.9, force=True)

    self.assertIs(result, True)
    ryzenadj.set_tdp_limits_mw.assert_called_once_with(
      24900, 29900, 34900
    )
    self.assertAlmostEqual(service.last_applied_spl, 24.9)

  def test_ryzenadj_failure_falls_back_to_wmi_firmware_step(self):
    service = auto_tdp.AutoTdpControllerService()
    service.enabled = True
    service.write_backend = "ryzenadj_mw"
    service.firmware_spl_increment = 1.0
    service.firmware_ranges = {
      "spl": (5, 35),
      "sppt": (5, 37),
      "fppt": (5, 45),
    }
    service.sppt_offset = 2
    service.fppt_offset = 4
    service.controller = auto_tdp.HandheldCompanionStyleController(
      5, 20, 60, 0.1
    )
    service.controller.spl = 16.4
    ryzenadj.set_tdp_limits_mw.return_value = False

    result = service._write_spl_now_locked(16.4)

    self.assertIsNone(result)
    self.assertEqual(service.write_backend, "lenovo_wmi")
    self.assertEqual(service.spl_increment, 1.0)
    self.assertEqual(service.controller.spl, 16.4)
    self.assertEqual(service.pending_spl, 16.0)

  def test_restore_writes_wmi_if_ryzenadj_fails(self):
    service = auto_tdp.AutoTdpControllerService()
    service.write_backend = "ryzenadj_mw"
    service.firmware_spl_increment = 1.0
    service.firmware_ranges = {
      "spl": (5, 35),
      "sppt": (5, 37),
      "fppt": (5, 45),
    }
    service.sppt_offset = 3
    service.fppt_offset = 6
    service.profile = {"tdp": 20}
    service.controller = auto_tdp.HandheldCompanionStyleController(
      5, 20, 60, 0.1
    )
    ryzenadj.set_tdp_limits_mw.return_value = False
    service._wait_for_write_cooldown_locked = Mock()

    service._restore_profile_locked()

    self.assertEqual(service.write_backend, "lenovo_wmi")
    service._wait_for_write_cooldown_locked.assert_called_once()
    cpu_utils.set_tdp.assert_called_once_with(
      20, 23, 26, return_readback=True
    )
    self.assertEqual(service.last_applied_spl, 20.0)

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

    cpu_utils.set_tdp.assert_called_once_with(
      15, 17, 19, return_readback=True
    )
    self.assertIsNone(service.pending_spl)
    self.assertEqual(service.last_applied_spl, 20.0)

  def test_controller_uses_latest_fps_sample_for_fast_recovery(self):
    service = auto_tdp.AutoTdpControllerService()
    service.enabled = True
    service.controller = Mock(spl=20.0)
    service.controller.update.return_value = 25.0
    service._apply_spl_locked = Mock(return_value=True)
    service.last_control_at = 0.0
    service.pending_samples = [
      auto_tdp.MangoHudSample(60),
      auto_tdp.MangoHudSample(18),
    ]

    with patch.object(auto_tdp.time, "monotonic", return_value=2.0):
      service._process_samples_locked(2.0)

    service.controller.update.assert_called_once_with(18.0)
    service._apply_spl_locked.assert_called_once_with(25.0)

  def test_absent_mangohud_socket_does_not_disable_profile_ownership(self):
    service = auto_tdp.AutoTdpControllerService()
    service.enabled = True
    service.owns_profile = True
    service.session_started_monotonic = 10.0

    service._handle_telemetry_health_locked(31.0)

    self.assertTrue(service.enabled)
    self.assertTrue(service.owns_profile)
    decky_plugin.logger.warning.assert_called_once()

  def test_initial_profile_starts_at_wmi_ceiling_and_uses_ryzenadj_step(self):
    service = auto_tdp.AutoTdpControllerService()
    service._supported_minimum = Mock(return_value=(
      5,
      35,
      1,
      {"spl": (5, 35), "sppt": (5, 37), "fppt": (5, 45)},
    ))
    ryzenadj.get_ryzenadj_path.return_value = "/usr/bin/ryzenadj"

    configured = service.configure(
      {
        "tdp": 20,
        "spptOffset": 3,
        "fpptOffset": 6,
        "autoTdpEnabled": True,
        "autoTdpTargetFps": 60,
      },
      "fine-step-profile",
    )

    self.assertTrue(configured)
    cpu_utils.set_tdp.assert_called_once_with(
      20, 23, 26, return_readback=True
    )
    self.assertEqual(service.write_backend, "ryzenadj_mw")
    self.assertAlmostEqual(service.spl_increment, 0.1)
    self.assertAlmostEqual(service.controller.spl, 20.0)
    self.assertAlmostEqual(service.pending_spl, 20.0)
    self.assertTrue(service.owns_profile)

  def test_initial_profile_uses_firmware_step_without_ryzenadj(self):
    service = auto_tdp.AutoTdpControllerService()
    service._supported_minimum = Mock(return_value=(
      5,
      35,
      2,
      {"spl": (5, 35), "sppt": (5, 37), "fppt": (5, 45)},
    ))

    configured = service.configure(
      {
        "tdp": 20,
        "spptOffset": 3,
        "fpptOffset": 6,
        "autoTdpEnabled": True,
        "autoTdpTargetFps": 60,
      },
      "wmi-step-profile",
    )

    self.assertTrue(configured)
    cpu_utils.set_tdp.assert_called_once_with(
      20, 23, 26, return_readback=True
    )
    self.assertEqual(service.write_backend, "lenovo_wmi")
    self.assertAlmostEqual(service.spl_increment, 2.0)
    self.assertEqual(service.last_applied_spl, 20.0)

  def test_same_profile_retries_after_telemetry_fallback(self):
    service = auto_tdp.AutoTdpControllerService()
    service.signature = ("default", True, 20, 3, 6, 60, 5, None)
    service.owns_profile = True
    service.enabled = False
    service.telemetry_failure_reason = "MangoHud telemetry became stale"
    service.profile = {"tdp": 20}
    service._supported_minimum = Mock(return_value=(
      5,
      35,
      1,
      {"spl": (5, 35), "sppt": (5, 37), "fppt": (5, 45)},
    ))

    profile = {
      "tdp": 20,
      "spptOffset": 3,
      "fpptOffset": 6,
      "autoTdpEnabled": True,
      "autoTdpTargetFps": 60,
    }

    # Routine polling must not repeatedly restart failed telemetry.
    configured = service.configure(profile, "default")
    self.assertTrue(configured)
    self.assertFalse(service.enabled)
    cpu_utils.set_tdp.assert_not_called()

    # An intentional profile application (such as switching games) retries it.
    configured = service.configure(
      profile, "default", retry_after_failure=True
    )

    self.assertTrue(configured)
    self.assertTrue(service.enabled)
    self.assertTrue(service.owns_profile)
    self.assertIsNone(service.telemetry_failure_reason)
    cpu_utils.set_tdp.assert_called_once_with(
      20, 23, 26, return_readback=True
    )

  def test_new_configuration_resets_logging_restart_guard(self):
    service = auto_tdp.AutoTdpControllerService()
    service.logging_restart_attempted = True
    service._supported_minimum = Mock(return_value=(
      5,
      35,
      1,
      {"spl": (5, 35), "sppt": (5, 37), "fppt": (5, 45)},
    ))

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

  def test_telemetry_fallback_recovers_when_fresh_samples_return(self):
    service = auto_tdp.AutoTdpControllerService()
    service.enabled = False
    service.owns_profile = True
    service.telemetry_failure_reason = "MangoHud telemetry became stale"
    service.minimum_spl = 5.0
    service.maximum_spl = 20.0
    service.spl_increment = 0.1
    service.target_fps = 60
    service.write_backend = "ryzenadj_mw"
    service.last_applied_spl = 17.4
    service.logging_started_monotonic = 10.0
    service.logging_started_at = 100.0
    service.log_path = "active.csv"
    service.csv_tail.read_new = Mock(
      return_value=[auto_tdp.MangoHudSample(60)]
    )

    with patch.object(service, "_discover_logging_locked"):
      service._handle_telemetry_recovery_locked(11.0)

    self.assertTrue(service.enabled)
    self.assertTrue(service.owns_profile)
    self.assertIsNone(service.telemetry_failure_reason)
    self.assertIsNone(service.telemetry_recovery_retry_at)
    self.assertIsNotNone(service.controller)
    self.assertAlmostEqual(service.controller.spl, 17.4)
    self.assertEqual(service.controller.previous_fps, 60)
    self.assertEqual(service.pending_samples, [])

  def test_telemetry_recovery_does_not_replay_old_rows_from_same_csv(self):
    tail = auto_tdp.MangoHudCsvTail()
    with tempfile.NamedTemporaryFile(mode="wb", delete=False) as stream:
      stream.write(b"fps,frametime\n59,16.9\n")
      path = stream.name

    try:
      self.assertEqual(
        [sample.fps for sample in tail.read_new(path)],
        [59.0],
      )

      service = auto_tdp.AutoTdpControllerService()
      service.enabled = False
      service.owns_profile = True
      service.telemetry_failure_reason = "MangoHud telemetry became stale"
      service.minimum_spl = 5.0
      service.maximum_spl = 20.0
      service.spl_increment = 0.1
      service.target_fps = 60
      service.write_backend = "ryzenadj_mw"
      service.last_applied_spl = 18.0
      service.logging_started_monotonic = 10.0
      service.logging_started_at = 100.0
      service.log_path = path
      service.csv_tail = tail

      with patch.object(service, "_discover_logging_locked"):
        service._handle_telemetry_recovery_locked(11.0)

        # The existing 59 FPS row predates recovery and must not reactivate it.
        self.assertFalse(service.enabled)
        self.assertIsNone(service.last_sample_at)

        with open(path, "ab") as stream:
          stream.write(b"61,16.4\n")

        service._handle_telemetry_recovery_locked(12.1)

      self.assertTrue(service.enabled)
      self.assertIsNone(service.telemetry_failure_reason)
      self.assertEqual(service.controller.previous_fps, 61)

    finally:
      os.unlink(path)

  def test_telemetry_recovery_waits_until_retry_deadline(self):
    service = auto_tdp.AutoTdpControllerService()
    service.enabled = False
    service.owns_profile = True
    service.telemetry_failure_reason = "MangoHud telemetry became stale"
    service.telemetry_recovery_retry_at = 15.0
    service.logging_started_monotonic = None
    service._discover_logging_locked = Mock()

    service._handle_telemetry_recovery_locked(14.0)
    service._discover_logging_locked.assert_not_called()

    service._handle_telemetry_recovery_locked(15.0)
    service._discover_logging_locked.assert_called_once_with(15.0)
    self.assertEqual(
      service.telemetry_recovery_retry_at,
      15.0 + auto_tdp.TELEMETRY_RECOVERY_RETRY_SECONDS,
    )

  def test_telemetry_recovery_retries_after_log_starts_without_samples(self):
    service = auto_tdp.AutoTdpControllerService()
    service.enabled = False
    service.owns_profile = True
    service.telemetry_failure_reason = "MangoHud telemetry became stale"
    service.logging_started_monotonic = 10.0
    service.logging_started_at = 100.0
    service.log_path = None
    service._discover_logging_locked = Mock()
    service._stop_logging_locked = Mock()

    service._handle_telemetry_recovery_locked(31.0)

    service._stop_logging_locked.assert_called_once()
    self.assertFalse(service.enabled)
    self.assertTrue(service.owns_profile)
    self.assertEqual(
      service.telemetry_recovery_retry_at,
      31.0 + auto_tdp.TELEMETRY_RECOVERY_RETRY_SECONDS,
    )

  def test_manual_max_tdp_override_deactivates_without_restoring_profile(self):
    service = auto_tdp.AutoTdpControllerService()
    service.owns_profile = True
    service.enabled = True
    service.profile = {"tdp": 20}
    service.stop = Mock()
    service.thread = Mock()
    service.thread.is_alive.return_value = True

    service.deactivate_for_manual_write()

    service.stop.assert_called_once_with(restore=False)
    self.assertTrue(service.shutdown_event.is_set())
    service.thread.join.assert_called_once_with(timeout=2)

  def test_worker_is_not_started_until_auto_tdp_owns_a_profile(self):
    service = auto_tdp.AutoTdpControllerService()

    service.start()

    self.assertIsNone(service.thread)

  def test_worker_stops_on_disabled_profile_and_restarts_when_reenabled(self):
    service = auto_tdp.AutoTdpControllerService()
    service.enabled = True
    service.owns_profile = True
    service._next_wait_seconds = Mock(return_value=30.0)

    service.start()
    first_thread = service.thread
    self.assertTrue(first_thread.is_alive())

    service.deactivate_for_manual_write()

    self.assertFalse(first_thread.is_alive())
    self.assertIsNone(service.thread)
    self.assertTrue(service.shutdown_event.is_set())

    service.enabled = True
    service.owns_profile = True
    service.start()
    second_thread = service.thread

    self.assertIsNot(second_thread, first_thread)
    self.assertTrue(second_thread.is_alive())

    service.shutdown()
    self.assertFalse(second_thread.is_alive())

  def test_worker_remains_available_for_telemetry_failure_recovery(self):
    service = auto_tdp.AutoTdpControllerService()
    service.enabled = False
    service.owns_profile = True
    service.telemetry_failure_reason = "MangoHud telemetry became stale"
    service._next_wait_seconds = Mock(return_value=30.0)

    service.start()
    worker = service.thread

    self.assertIsNotNone(worker)
    self.assertTrue(worker.is_alive())

    service.shutdown()
    self.assertFalse(worker.is_alive())

  def test_restore_after_fallback_uses_effective_profile_ceiling(self):
    service = auto_tdp.AutoTdpControllerService()
    service.profile = {"tdp": 25}
    service.maximum_spl = 18.0
    service.controller = None
    service.write_backend = "ryzenadj_mw"
    service._apply_spl_locked = Mock(return_value=True)

    service._restore_profile_locked()

    service._apply_spl_locked.assert_called_once_with(18.0, force=True)

  def test_find_latest_log_ignores_mangohud_summary_csv(self):
    path = os.path.join(PY_MODULES, "mangohud.py")
    spec = importlib.util.spec_from_file_location("mangohud_real_for_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    with tempfile.TemporaryDirectory() as log_dir:
      live_log = os.path.join(log_dir, "game_2026-12-21_12-00-00.csv")
      summary_log = os.path.join(log_dir, "game_2026-12-21_12-00-00_summary.csv")
      with open(live_log, "w", encoding="utf-8") as stream:
        stream.write("fps,frametime\\n60,16.7\\n")
      with open(summary_log, "w", encoding="utf-8") as stream:
        stream.write("Average FPS,Average Frame Time\\n60,16.7\\n")
      os.utime(live_log, (100, 100))
      os.utime(summary_log, (200, 200))

      with patch.object(module, "get_log_directory", return_value=log_dir):
        self.assertEqual(module.find_latest_log(50), live_log)

  def test_mangohud_log_retention_preserves_active_csv_and_prunes_oldest(self):
    path = os.path.join(PY_MODULES, "mangohud.py")
    spec = importlib.util.spec_from_file_location("mangohud_cleanup_for_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    with tempfile.TemporaryDirectory() as log_dir:
      oldest = os.path.join(log_dir, "oldest.csv")
      newer = os.path.join(log_dir, "newer.csv")
      active = os.path.join(log_dir, "active.csv")
      base_mtime = time.time()
      for index, file_path in enumerate((oldest, newer, active)):
        with open(file_path, "wb") as stream:
          stream.write(b"1234")
        os.utime(file_path, (base_mtime + index, base_mtime + index))

      with patch.object(module, "get_log_directory", return_value=log_dir), patch.object(
        module, "MAX_LOG_DIRECTORY_BYTES", 8
      ), patch.object(module, "MAX_LOG_FILES", 10), patch.object(
        module, "MAX_LOG_AGE_SECONDS", 10**9
      ):
        removed = module.cleanup_logs(active_path=active)

      self.assertEqual(removed, 1)
      self.assertFalse(os.path.exists(oldest))
      self.assertTrue(os.path.exists(newer))
      self.assertTrue(os.path.exists(active))

  def test_csv_tail_reads_fps_without_parsing_frametime(self):
    tail = auto_tdp.MangoHudCsvTail()
    with tempfile.NamedTemporaryFile(mode="wb", delete=False) as stream:
      stream.write(b"fps,frametime\n59.5,not-a-number\n")
      path = stream.name

    try:
      samples = tail.read_new(path)
      self.assertEqual(len(samples), 1)
      self.assertAlmostEqual(samples[0].fps, 59.5)
      self.assertFalse(hasattr(samples[0], "frametime_ms"))
      self.assertEqual(tail.read_new(path), [])
    finally:
      os.unlink(path)


if __name__ == "__main__":
  unittest.main()
