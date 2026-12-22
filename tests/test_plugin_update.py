"""Tests for plugin settings reset cleanup."""

import importlib.util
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

if "decky_plugin" not in sys.modules:
  decky_plugin = types.ModuleType("decky_plugin")
  decky_plugin.logger = types.SimpleNamespace(
    info=Mock(), warning=Mock(), error=Mock()
  )
  sys.modules["decky_plugin"] = decky_plugin

spec = importlib.util.spec_from_file_location(
  "plugin_update_reset_test",
  os.path.join(PY_MODULES, "plugin_update.py"),
)
plugin_update = importlib.util.module_from_spec(spec)
spec.loader.exec_module(plugin_update)


class PluginSettingsResetTests(unittest.TestCase):
  def test_reset_removes_settings_and_resets_fork_managed_state(self):
    with tempfile.TemporaryDirectory() as directory:
      settings_dir = os.path.join(directory, "settings", "SimpleDeckyTDP")
      os.makedirs(settings_dir)
      with open(os.path.join(settings_dir, "settings.json"), "w", encoding="utf-8") as stream:
        stream.write('{"pollRate": 5000}')
      with open(os.path.join(settings_dir, "other-config.json"), "w", encoding="utf-8") as stream:
        stream.write("{}")

      auto_tdp = types.ModuleType("auto_tdp")
      auto_tdp.shutdown = Mock()
      sched_ext = types.ModuleType("sched_ext")
      sched_ext.apply_profile = Mock(return_value={"success": True})
      charge_limit = types.ModuleType("charge_limit")
      charge_limit.supports_charge_limit = Mock(return_value=True)
      mangohud = types.ModuleType("mangohud")
      mangohud.reset_plugin_configuration = Mock(return_value=True)
      devices = types.ModuleType("devices")
      devices.rog_ally = types.SimpleNamespace(set_charge_limit=Mock(return_value=True))

      modules = {
        "auto_tdp": auto_tdp,
        "sched_ext": sched_ext,
        "charge_limit": charge_limit,
        "mangohud": mangohud,
        "devices": devices,
      }

      with patch.dict(os.environ, {"DECKY_PLUGIN_SETTINGS_DIR": settings_dir}), patch.dict(
        sys.modules, modules
      ), patch.object(
        plugin_update, "restart_decky_loader", return_value="restarted"
      ) as restart:
        result = plugin_update.reset_settings()

      self.assertTrue(result["success"])
      self.assertEqual(result["warnings"], [])
      self.assertFalse(os.path.exists(settings_dir))
      auto_tdp.shutdown.assert_called_once_with()
      sched_ext.apply_profile.assert_called_once_with({
        "scheduler": "system",
        "mode": 0,
      })
      devices.rog_ally.set_charge_limit.assert_called_once_with(100)
      mangohud.reset_plugin_configuration.assert_called_once_with()
      restart.assert_called_once_with()

  def test_reset_does_not_fail_when_optional_runtime_controls_are_unavailable(self):
    with tempfile.TemporaryDirectory() as directory:
      settings_dir = os.path.join(directory, "settings", "SimpleDeckyTDP")
      os.makedirs(settings_dir)
      auto_tdp = types.ModuleType("auto_tdp")
      auto_tdp.shutdown = Mock()
      sched_ext = types.ModuleType("sched_ext")
      sched_ext.apply_profile = Mock(side_effect=RuntimeError("scx_loader missing"))
      charge_limit = types.ModuleType("charge_limit")
      charge_limit.supports_charge_limit = Mock(return_value=False)
      mangohud = types.ModuleType("mangohud")
      mangohud.reset_plugin_configuration = Mock(return_value=True)
      devices = types.ModuleType("devices")
      modules = {
        "auto_tdp": auto_tdp,
        "sched_ext": sched_ext,
        "charge_limit": charge_limit,
        "mangohud": mangohud,
        "devices": devices,
      }

      with patch.dict(os.environ, {"DECKY_PLUGIN_SETTINGS_DIR": settings_dir}), patch.dict(
        sys.modules, modules
      ), patch.object(plugin_update, "restart_decky_loader", return_value="restarted"):
        result = plugin_update.reset_settings()

      self.assertTrue(result["success"])
      self.assertTrue(any("sched-ext reset" in item for item in result["warnings"]))
      self.assertFalse(os.path.exists(settings_dir))


if __name__ == "__main__":
  unittest.main()
