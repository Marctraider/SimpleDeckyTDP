"""Tests for Steam Game Mode's Gamescope mangoapp telemetry integration."""

import importlib.util
import os
import sys
import tempfile
import types
import unittest
from unittest.mock import Mock, patch


ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
PY_MODULES = os.path.join(ROOT, "py_modules")

# The Auto TDP test module installs a Decky logger stub during discovery. Keep
# this test independently importable when it is run on its own as well.
if "decky_plugin" not in sys.modules:
  decky_plugin = types.ModuleType("decky_plugin")
  decky_plugin.logger = types.SimpleNamespace(
    info=Mock(), warning=Mock(), error=Mock()
  )
  sys.modules["decky_plugin"] = decky_plugin

spec = importlib.util.spec_from_file_location(
  "mangohud_real_mangoapp_test",
  os.path.join(PY_MODULES, "mangohud.py"),
)
mangohud = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mangohud)


class MangoappLoggingConfigTests(unittest.TestCase):
  def test_enable_injects_autostart_logging_into_live_config(self):
    with tempfile.TemporaryDirectory() as directory:
      config_path = os.path.join(directory, "mangohud.123")
      log_dir = os.path.join(directory, "auto-tdp-logs")
      with open(config_path, "w", encoding="utf-8") as stream:
        stream.write("fps_limit=60\nvsync=0\n")

      with patch.object(
        mangohud, "find_mangoapp_config", return_value=(config_path, None)
      ), patch.object(mangohud, "_ensure_directory"):
        result = mangohud.enable_mangoapp_logging(log_dir, 250)

      self.assertEqual(result, config_path)
      with open(config_path, "r", encoding="utf-8") as stream:
        content = stream.read()
      self.assertIn("fps_limit=60", content)
      self.assertIn("output_folder=" + log_dir, content)
      self.assertIn("autostart_log=1", content)
      self.assertIn("log_interval=250", content)
      self.assertEqual(content.count(mangohud.MANGOAPP_LOG_BEGIN), 1)
      self.assertEqual(content.count(mangohud.MANGOAPP_LOG_END), 1)

  def test_enable_is_idempotent_and_reinserts_after_steam_overwrite(self):
    with tempfile.TemporaryDirectory() as directory:
      config_path = os.path.join(directory, "mangohud.123")
      log_dir = os.path.join(directory, "auto-tdp-logs")
      original = "fps_limit=45\n"
      with open(config_path, "w", encoding="utf-8") as stream:
        stream.write(original)

      with patch.object(
        mangohud, "find_mangoapp_config", return_value=(config_path, None)
      ), patch.object(mangohud, "_ensure_directory"):
        mangohud.enable_mangoapp_logging(log_dir, 250)
        with open(config_path, "r", encoding="utf-8") as stream:
          first = stream.read()

        mangohud.enable_mangoapp_logging(log_dir, 250)
        with open(config_path, "r", encoding="utf-8") as stream:
          second = stream.read()

        self.assertEqual(first, second)
        self.assertEqual(second.count(mangohud.MANGOAPP_LOG_BEGIN), 1)

        # Steam may regenerate its temporary config when overlay settings change.
        with open(config_path, "w", encoding="utf-8") as stream:
          stream.write("fps_limit=30\n")

        mangohud.enable_mangoapp_logging(log_dir, 250)
        with open(config_path, "r", encoding="utf-8") as stream:
          recovered = stream.read()

      self.assertIn("fps_limit=30", recovered)
      self.assertIn("autostart_log=1", recovered)
      self.assertEqual(recovered.count(mangohud.MANGOAPP_LOG_BEGIN), 1)

  def test_disable_removes_only_simpledeckytdp_block(self):
    with tempfile.TemporaryDirectory() as directory:
      config_path = os.path.join(directory, "mangohud.123")
      log_dir = os.path.join(directory, "auto-tdp-logs")
      with open(config_path, "w", encoding="utf-8") as stream:
        stream.write("fps_limit=60\nvsync=0\n")

      with patch.object(
        mangohud, "find_mangoapp_config", return_value=(config_path, None)
      ), patch.object(mangohud, "_ensure_directory"):
        mangohud.enable_mangoapp_logging(log_dir, 250)

      self.assertTrue(mangohud.disable_mangoapp_logging(config_path))
      with open(config_path, "r", encoding="utf-8") as stream:
        content = stream.read()

      self.assertIn("fps_limit=60", content)
      self.assertIn("vsync=0", content)
      self.assertNotIn(mangohud.MANGOAPP_LOG_BEGIN, content)
      self.assertNotIn("autostart_log=1", content)

class MangoHudProfileTests(unittest.TestCase):
  def test_apply_profile_writes_fps_limiter_without_legacy_telemetry(self):
    with tempfile.TemporaryDirectory() as directory:
      config_dir = os.path.join(directory, "MangoHud")
      os.makedirs(config_dir)
      config_path = os.path.join(config_dir, "MangoHud.conf")
      with open(config_path, "w", encoding="utf-8") as stream:
        stream.write("vsync=0\\nfps_limit=30\\nfps_limit_method=late\\n")

      with patch.object(mangohud, "get_config_path", return_value=config_path), \\
           patch.object(mangohud, "_target_user_owner", return_value=None):
        result = mangohud.apply_profile({
          "fpsLimitEnabled": True,
          "fpsLimit": 45,
          "fpsLimitMethod": "early",
        })

      self.assertEqual(result, config_path)
      with open(config_path, "r", encoding="utf-8") as stream:
        content = stream.read()

      self.assertIn("vsync=0", content)
      self.assertIn("fps_limit=45", content)
      self.assertIn("fps_limit_method=early", content)
      self.assertNotIn("autostart_log", content)
      self.assertNotIn("output_folder", content)

  def test_apply_profile_disables_fps_limit_when_profile_option_is_off(self):
    with tempfile.TemporaryDirectory() as directory:
      config_path = os.path.join(directory, "MangoHud.conf")
      with open(config_path, "w", encoding="utf-8") as stream:
        stream.write("fps_limit=60\\n")

      with patch.object(mangohud, "get_config_path", return_value=config_path), \\
           patch.object(mangohud, "_target_user_owner", return_value=None):
        mangohud.apply_profile({"fpsLimitEnabled": False})

      with open(config_path, "r", encoding="utf-8") as stream:
        content = stream.read()

      self.assertIn("fps_limit=0", content)
      self.assertIn("fps_limit_method=late", content)


if __name__ == "__main__":
  unittest.main()
