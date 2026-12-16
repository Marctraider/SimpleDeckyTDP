import os
import re

DEFAULT_FPS_LIMIT = 60
DEFAULT_FPS_LIMIT_METHOD = "late"
MANAGED_HEADER = "# Managed by SimpleDeckyTDP: FPS limiter"


def get_config_path():
  config_home = os.environ.get("XDG_CONFIG_HOME")
  if not config_home:
    home = os.path.expanduser("~")
    if not home or home == "~":
      raise RuntimeError("Could not determine the user's config directory")
    config_home = os.path.join(home, ".config")
  return os.path.join(config_home, "MangoHud", "MangoHud.conf")


def _is_active_option(line, option):
  return re.match(r"^\\s*" + re.escape(option) + r"\\s*=", line) is not None


def apply_profile(profile):
  profile = profile or {}
  enabled = bool(profile.get("fpsLimitEnabled", False))

  try:
    fps_limit = int(profile.get("fpsLimit", DEFAULT_FPS_LIMIT))
  except (TypeError, ValueError):
    fps_limit = DEFAULT_FPS_LIMIT
  fps_limit = max(1, min(144, fps_limit)) if enabled else 0

  method = profile.get("fpsLimitMethod", DEFAULT_FPS_LIMIT_METHOD)
  if method not in ("early", "late"):
    method = DEFAULT_FPS_LIMIT_METHOD

  config_path = get_config_path()
  config_dir = os.path.dirname(config_path)
  os.makedirs(config_dir, exist_ok=True)

  try:
    with open(config_path, "r", encoding="utf-8") as config_file:
      existing_content = config_file.read()
  except FileNotFoundError:
    existing_content = ""

  lines = existing_content.splitlines()
  preserved_lines = [
    line for line in lines
    if not _is_active_option(line, "fps_limit")
    and not _is_active_option(line, "fps_limit_method")
    and line.strip() != MANAGED_HEADER
  ]

  content = "\\n".join(preserved_lines).rstrip()
  if content:
    content += "\\n\\n"
  content += (
    f"{MANAGED_HEADER}\\n"
    f"fps_limit={fps_limit}\\n"
    f"fps_limit_method={method}\\n"
  )

  if content == existing_content:
    return config_path

  # Keep the existing inode: MangoHud watches this file for IN_MODIFY and
  # reloads the config after the write. This also preserves symlink targets.
  with open(config_path, "w", encoding="utf-8") as config_file:
    config_file.write(content)
    config_file.flush()
    os.fsync(config_file.fileno())

  return config_path


def initialize():
  return apply_profile({})
