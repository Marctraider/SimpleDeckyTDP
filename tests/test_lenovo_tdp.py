"""Regression tests for Lenovo SPL/SPPT/FPPT write avoidance and readback."""

import importlib.util
import os
import sys
import tempfile
import types
import unittest
from unittest.mock import Mock, patch


ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
MODULE_PATH = os.path.join(ROOT, "py_modules", "devices", "lenovo.py")

if "decky_plugin" not in sys.modules:
  decky_plugin = types.ModuleType("decky_plugin")
  decky_plugin.logger = types.SimpleNamespace(
    info=Mock(), warning=Mock(), error=Mock()
  )
  sys.modules["decky_plugin"] = decky_plugin

spec = importlib.util.spec_from_file_location("lenovo_tdp_regression", MODULE_PATH)
lenovo = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lenovo)


class LenovoTdpWriteTests(unittest.TestCase):
  TARGET = {"spl": 20, "sppt": 23, "fppt": 26}

  def _profile_directory(self, profile):
    directory = tempfile.TemporaryDirectory()
    with open(os.path.join(directory.name, "profile"), "w", encoding="utf-8") as stream:
      stream.write(profile)
    self.addCleanup(directory.cleanup)
    return directory.name

  def test_custom_profile_with_matching_limits_skips_all_writes(self):
    profile_dir = self._profile_directory("custom")
    readback = Mock(return_value=dict(self.TARGET))

    with patch.object(lenovo, "clamp_tdp_limits", return_value=(20, 23, 26)), patch.object(
      lenovo, "supports_wmi_tdp", return_value=True
    ), patch.object(
      lenovo, "get_platform_profile_path", return_value=profile_dir
    ), patch.object(
      lenovo, "read_current_tdp_values", readback
    ), patch.object(
      lenovo, "write_and_verify_tdp"
    ) as write, patch.object(
      lenovo, "set_platform_profile"
    ) as set_profile, patch.object(
      lenovo, "sleep"
    ):
      result = lenovo.set_tdp(20, 23, 26, return_readback=True)

    self.assertEqual(result, self.TARGET)
    readback.assert_called_once_with()
    write.assert_not_called()
    set_profile.assert_not_called()

  def test_matching_values_in_non_custom_profile_still_enters_custom_and_writes(self):
    profile_dir = self._profile_directory("balanced")
    with patch.object(lenovo, "clamp_tdp_limits", return_value=(20, 23, 26)), patch.object(
      lenovo, "supports_wmi_tdp", return_value=True
    ), patch.object(
      lenovo, "get_platform_profile_path", return_value=profile_dir
    ), patch.object(
      lenovo, "read_current_tdp_values", return_value=dict(self.TARGET)
    ), patch.object(
      lenovo, "set_platform_profile", return_value=True
    ) as set_profile, patch.object(
      lenovo, "write_and_verify_tdp", return_value=(True, dict(self.TARGET))
    ) as write, patch.object(
      lenovo, "sleep"
    ):
      result = lenovo.set_tdp(20, 23, 26, return_readback=True, max_retries=1)

    self.assertEqual(result, self.TARGET)
    set_profile.assert_called_once_with("custom")
    write.assert_called_once_with(20, 23, 26)

  def test_mismatched_custom_values_use_verified_write_readback(self):
    profile_dir = self._profile_directory("custom")
    applied = {"spl": 19, "sppt": 22, "fppt": 25}
    with patch.object(lenovo, "clamp_tdp_limits", return_value=(19, 22, 25)), patch.object(
      lenovo, "supports_wmi_tdp", return_value=True
    ), patch.object(
      lenovo, "get_platform_profile_path", return_value=profile_dir
    ), patch.object(
      lenovo, "read_current_tdp_values", return_value=dict(self.TARGET)
    ), patch.object(
      lenovo, "write_and_verify_tdp", return_value=(True, applied)
    ) as write:
      result = lenovo.set_tdp(19, 22, 25, return_readback=True, max_retries=1)

    self.assertEqual(result, applied)
    write.assert_called_once_with(19, 22, 25)

  def test_readback_is_returned_only_after_all_three_values_verify(self):
    applied = dict(self.TARGET)
    with patch.object(lenovo, "set_suffix_tdp", return_value=True) as write, patch.object(
      lenovo, "read_current_tdp_values", return_value=applied
    ) as readback:
      success, values = lenovo.write_and_verify_tdp(20, 23, 26)

    self.assertTrue(success)
    self.assertEqual(values, applied)
    self.assertEqual(write.call_count, 3)
    readback.assert_called_once_with()

  def test_existing_retry_and_profile_bounce_path_is_preserved(self):
    profile_dir = self._profile_directory("custom")
    mismatch = {"spl": 18, "sppt": 21, "fppt": 24}
    attempts = [(False, mismatch), (True, dict(self.TARGET))]
    with patch.object(lenovo, "clamp_tdp_limits", return_value=(20, 23, 26)), patch.object(
      lenovo, "supports_wmi_tdp", return_value=True
    ), patch.object(
      lenovo, "get_platform_profile_path", return_value=profile_dir
    ), patch.object(
      lenovo, "read_current_tdp_values", return_value=mismatch
    ), patch.object(
      lenovo, "write_and_verify_tdp", side_effect=attempts
    ) as write, patch.object(
      lenovo, "bounce_back_to_custom", return_value=True
    ) as bounce, patch.object(
      lenovo, "sleep"
    ):
      result = lenovo.set_tdp(20, 23, 26, return_readback=True, max_retries=2)

    self.assertEqual(result, self.TARGET)
    self.assertEqual(write.call_count, 2)
    bounce.assert_called_once_with()

  def test_legacy_callers_still_receive_boolean_success(self):
    profile_dir = self._profile_directory("custom")
    with patch.object(lenovo, "clamp_tdp_limits", return_value=(20, 23, 26)), patch.object(
      lenovo, "supports_wmi_tdp", return_value=True
    ), patch.object(
      lenovo, "get_platform_profile_path", return_value=profile_dir
    ), patch.object(
      lenovo, "read_current_tdp_values", return_value=dict(self.TARGET)
    ):
      result = lenovo.set_tdp(20, 23, 26)

    self.assertIs(result, True)


if __name__ == "__main__":
  unittest.main()
