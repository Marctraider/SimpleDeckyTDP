"""Tests for Steam Game Mode's Gamescope mangoapp telemetry integration."""

import importlib.util
import os
import stat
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
        result = mangohud.enable_mangoapp_logging(log_dir, 115)

      self.assertEqual(result, config_path)
      with open(config_path, "r", encoding="utf-8") as stream:
        content = stream.read()
      self.assertIn("fps_limit=60", content)
      self.assertIn("output_folder=" + log_dir, content)
      self.assertIn("autostart_log=1", content)
      self.assertIn("log_interval=115", content)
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
        mangohud.enable_mangoapp_logging(log_dir, 115)
        with open(config_path, "r", encoding="utf-8") as stream:
          first = stream.read()

        mangohud.enable_mangoapp_logging(log_dir, 115)
        with open(config_path, "r", encoding="utf-8") as stream:
          second = stream.read()

        self.assertEqual(first, second)
        self.assertEqual(second.count(mangohud.MANGOAPP_LOG_BEGIN), 1)

        # Steam may regenerate its temporary config when overlay settings change.
        with open(config_path, "w", encoding="utf-8") as stream:
          stream.write("fps_limit=30\n")

        mangohud.enable_mangoapp_logging(log_dir, 115)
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
        mangohud.enable_mangoapp_logging(log_dir, 115)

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
        stream.write("vsync=0\nfps_limit=30\nfps_limit_method=late\n")

      with patch.object(mangohud, "get_config_path", return_value=config_path), patch.object(mangohud, "_target_user_owner", return_value=None):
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

  def test_apply_profile_does_not_replace_file_when_fps_settings_are_unchanged(self):
    with tempfile.TemporaryDirectory() as directory:
      config_path = os.path.join(directory, "MangoHud.conf")
      existing = (
        "vsync=0\n\n"
        f"{mangohud.MANAGED_HEADER}\n"
        "no_display\n"
        "fps_limit=60\n"
        "fps_limit_method=late\n"
      )
      with open(config_path, "w", encoding="utf-8") as stream:
        stream.write(existing)

      with patch.object(mangohud, "get_config_path", return_value=config_path), patch.object(
        mangohud, "_target_user_owner", return_value=None
      ), patch.object(mangohud, "_write_mangohud_config_atomically") as write_config:
        result = mangohud.apply_profile({
          "fpsLimitEnabled": True,
          "fpsLimit": 60,
          "fpsLimitMethod": "late",
        })

      self.assertEqual(result, config_path)
      write_config.assert_not_called()
      with open(config_path, "r", encoding="utf-8") as stream:
        self.assertEqual(stream.read(), existing)

  def test_apply_profile_disables_fps_limit_when_profile_option_is_off(self):
    with tempfile.TemporaryDirectory() as directory:
      config_path = os.path.join(directory, "MangoHud.conf")
      with open(config_path, "w", encoding="utf-8") as stream:
        stream.write("fps_limit=60\n")

      with patch.object(mangohud, "get_config_path", return_value=config_path), patch.object(mangohud, "_target_user_owner", return_value=None):
        mangohud.apply_profile({"fpsLimitEnabled": False})

      with open(config_path, "r", encoding="utf-8") as stream:
        content = stream.read()

      self.assertIn("fps_limit=0", content)
      self.assertIn("fps_limit_method=late", content)


  def test_disabled_limiter_keeps_managed_lines_and_sets_limit_to_zero(self):
    with tempfile.TemporaryDirectory() as directory:
      config_path = os.path.join(directory, "MangoHud.conf")
      original = (
        "vsync=0\n"
        "fps_limit=72\n"
        "fps_limit_method=early\n"
        "no_display\n"
        "# fps_limit=55\n"
        "toggle_hud=Shift_R\n"
      )
      with open(config_path, "w", encoding="utf-8") as stream:
        stream.write(original)

      with patch.object(mangohud, "get_config_path", return_value=config_path), patch.object(
        mangohud, "_target_user_owner", return_value=None
      ):
        mangohud.apply_profile({
          "fpsLimitEnabled": False,
          "fpsLimit": 72,
          "fpsLimitMethod": "early",
        })

      with open(config_path, "r", encoding="utf-8") as stream:
        content = stream.read()

      active_lines = [
        line.strip()
        for line in content.splitlines()
        if line.strip() and not line.lstrip().startswith("#")
      ]
      self.assertEqual(active_lines.count("fps_limit=0"), 1)
      self.assertEqual(active_lines.count("fps_limit_method=early"), 1)
      self.assertEqual(active_lines.count("no_display"), 1)
      self.assertIn("vsync=0", active_lines)
      self.assertIn("toggle_hud=Shift_R", active_lines)
      self.assertIn("# fps_limit=55", content)

  def test_atomic_replace_keeps_old_config_until_complete_file_is_ready(self):
    with tempfile.TemporaryDirectory() as directory:
      config_path = os.path.join(directory, "MangoHud.conf")
      original = "vsync=0\n"
      with open(config_path, "w", encoding="utf-8") as stream:
        stream.write(original)

      real_replace = os.replace
      replace_calls = []

      def inspect_then_replace(source, destination):
        with open(destination, "r", encoding="utf-8") as stream:
          self.assertEqual(stream.read(), original)
        with open(source, "r", encoding="utf-8") as stream:
          staged = stream.read()
        self.assertIn("fps_limit=0\n", staged)
        self.assertIn("fps_limit_method=late\n", staged)
        replace_calls.append((source, destination))
        real_replace(source, destination)

      with patch.object(mangohud, "get_config_path", return_value=config_path), patch.object(
        mangohud, "_target_user_owner", return_value=None
      ), patch.object(mangohud.os, "replace", side_effect=inspect_then_replace):
        mangohud.apply_profile({"fpsLimitEnabled": False})

      self.assertEqual(len(replace_calls), 1)
      with open(config_path, "r", encoding="utf-8") as stream:
        updated = stream.read()
      self.assertIn("fps_limit=0\n", updated)
      self.assertIn("no_display\n", updated)

  def test_atomic_write_preserves_existing_file_permissions(self):
    with tempfile.TemporaryDirectory() as directory:
      config_path = os.path.join(directory, "MangoHud.conf")
      with open(config_path, "w", encoding="utf-8") as stream:
        stream.write("vsync=0\n")
      os.chmod(config_path, 0o640)

      with patch.object(mangohud, "get_config_path", return_value=config_path), patch.object(
        mangohud, "_target_user_owner", return_value=None
      ):
        mangohud.apply_profile({"fpsLimitEnabled": False})

      self.assertEqual(stat.S_IMODE(os.stat(config_path).st_mode), 0o640)

  def test_atomic_write_keeps_symlink_and_updates_its_target(self):
    with tempfile.TemporaryDirectory() as directory:
      target_path = os.path.join(directory, "custom.conf")
      config_path = os.path.join(directory, "MangoHud.conf")
      with open(target_path, "w", encoding="utf-8") as stream:
        stream.write("vsync=0\n")
      os.symlink(target_path, config_path)

      with patch.object(mangohud, "get_config_path", return_value=config_path), patch.object(
        mangohud, "_target_user_owner", return_value=None
      ):
        mangohud.apply_profile({"fpsLimitEnabled": False})

      self.assertTrue(os.path.islink(config_path))
      with open(target_path, "r", encoding="utf-8") as stream:
        content = stream.read()
      self.assertIn("fps_limit=0\n", content)


class MangoHudResetTests(unittest.TestCase):
  def test_reset_removes_plugin_config_but_preserves_user_directives_and_logs(self):
    with tempfile.TemporaryDirectory() as directory:
      config_path = os.path.join(directory, "MangoHud.conf")
      mangoapp_path = os.path.join(directory, "mangohud.123")
      log_dir = os.path.join(directory, "auto-tdp-logs")
      os.makedirs(log_dir)
      with open(os.path.join(log_dir, "session.csv"), "w", encoding="utf-8") as stream:
        stream.write("fps\\n60\\n")

      with open(config_path, "w", encoding="utf-8") as stream:
        stream.write(
          "vsync=0\\n"
          f"{mangohud.MANAGED_HEADER}\\n"
          "no_display\\n"
          "fps_limit=45\\n"
          "fps_limit_method=early\\n"
        )

      with open(mangoapp_path, "w", encoding="utf-8") as stream:
        stream.write(
          "vsync=0\\n"
          f"{mangohud.MANGOAPP_LOG_BEGIN}\\n"
          "output_folder=/tmp/auto-tdp-logs\\n"
          "autostart_log=1\\n"
          "log_interval=115\\n"
          f"{mangohud.MANGOAPP_LOG_END}\\n"
        )

      with patch.object(mangohud, "get_config_path", return_value=config_path), patch.object(
        mangohud, "get_log_directory", return_value=log_dir
      ), patch.object(
        mangohud, "find_mangoapp_config", return_value=(None, None)
      ), patch.object(
        mangohud.glob, "glob", return_value=[mangoapp_path]
      ), patch.object(
        mangohud, "_target_user_owner", return_value=None
      ):
        result = mangohud.reset_plugin_configuration()

      self.assertTrue(result)
      with open(config_path, "r", encoding="utf-8") as stream:
        user_config = stream.read()
      self.assertEqual(user_config, "vsync=0\\n")
      with open(mangoapp_path, "r", encoding="utf-8") as stream:
        game_config = stream.read()
      self.assertIn("vsync=0", game_config)
      self.assertNotIn(mangohud.MANGOAPP_LOG_BEGIN, game_config)
      self.assertNotIn("autostart_log=1", game_config)
      self.assertFalse(os.path.exists(log_dir))

  def test_reset_deletes_mangohud_conf_when_it_contains_only_plugin_settings(self):
    with tempfile.TemporaryDirectory() as directory:
      config_path = os.path.join(directory, "MangoHud.conf")
      log_dir = os.path.join(directory, "auto-tdp-logs")
      with open(config_path, "w", encoding="utf-8") as stream:
        stream.write(
          f"{mangohud.MANAGED_HEADER}\\n"
          "no_display\\n"
          "fps_limit=0\\n"
          "fps_limit_method=late\\n"
        )

      with patch.object(mangohud, "get_config_path", return_value=config_path), patch.object(
        mangohud, "get_log_directory", return_value=log_dir
      ), patch.object(
        mangohud, "find_mangoapp_config", return_value=(None, None)
      ), patch.object(
        mangohud.glob, "glob", return_value=[]
      ):
        result = mangohud.reset_plugin_configuration()

      self.assertTrue(result)
      self.assertFalse(os.path.exists(config_path))


if __name__ == "__main__":
  unittest.main()
