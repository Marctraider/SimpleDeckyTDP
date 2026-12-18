import os
import pwd
import re

import decky_plugin

DEFAULT_FPS_LIMIT = 60
DEFAULT_FPS_LIMIT_METHOD = "late"
MANAGED_HEADER = "# Managed by SimpleDeckyTDP: FPS limiter"


def get_config_path():
  # CachyOS Handheld sets DECKY_USER_HOME because Decky plugins may run as
  # root (this plugin declares the root flag), while MangoHud runs as the
  # normal Steam user. Do not use expanduser("~") in that case: it is /root.
  user_home = (
    getattr(decky_plugin, "DECKY_USER_HOME", None)
    or os.environ.get("DECKY_USER_HOME")
  )

  if user_home:
    config_home = os.path.join(user_home, ".config")
  elif os.geteuid() == 0:
    # Never silently create /root/.config/MangoHud when the Steam user's home
    # cannot be determined.
    raise RuntimeError("Decky runs as root but DECKY_USER_HOME is unavailable")
  else:
    config_home = os.environ.get("XDG_CONFIG_HOME")
    if not config_home:
      home = os.path.expanduser("~")
      if not home or home == "~":
        raise RuntimeError("Could not determine the user's config directory")
      config_home = os.path.join(home, ".config")

  return os.path.join(config_home, "MangoHud", "MangoHud.conf")


def _target_user_owner():
  # On CachyOS Handheld, DECKY_USER identifies the normal Steam user.
  username = os.environ.get("DECKY_USER")
  if not username or os.geteuid() != 0:
    return None

  try:
    account = pwd.getpwnam(username)
    return account.pw_uid, account.pw_gid
  except KeyError:
    return None


def _ensure_directory(config_dir, owner):
  missing_directories = []
  current = config_dir

  while current and not os.path.exists(current):
    missing_directories.append(current)
    parent = os.path.dirname(current)
    if parent == current:
      break
    current = parent

  os.makedirs(config_dir, exist_ok=True)

  # Directories created by the root Decky process must remain usable by the
  # normal handheld user and MangoHud.
  if owner:
    for directory in reversed(missing_directories):
      os.chown(directory, owner[0], owner[1])
      os.chmod(directory, 0o755)


def _is_active_option(line, option):
  return re.match(r"^\s*" + re.escape(option) + r"\s*=", line) is not None


def _is_active_flag(line, option):
  # MangoHud options such as no_display are standalone flags, not key=value.
  # Ignore an optional trailing comment, but leave commented-out settings alone.
  return re.match(r"^\s*" + re.escape(option) + r"\s*(?:#.*)?$", line) is not None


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
  owner = _target_user_owner()
  _ensure_directory(config_dir, owner)

  try:
    with open(config_path, "r", encoding="utf-8") as config_file:
      existing_content = config_file.read()
    config_existed = True
  except FileNotFoundError:
    existing_content = ""
    config_existed = False

  lines = existing_content.splitlines()
  preserved_lines = [
    line for line in lines
    if not _is_active_option(line, "fps_limit")
    and not _is_active_option(line, "fps_limit_method")
    and not _is_active_flag(line, "no_display")
    and line.strip() != MANAGED_HEADER
  ]

  content = "\n".join(preserved_lines).rstrip()
  if content:
    content += "\n\n"
  content += (
    f"{MANAGED_HEADER}\n"
    "no_display\n"
    f"fps_limit={fps_limit}\n"
    f"fps_limit_method={method}\n"
  )

  if content == existing_content:
    return config_path

  # Keep the existing inode: MangoHud watches this file for IN_MODIFY and
  # reloads the config after the write. This also preserves symlink targets.
  with open(config_path, "w", encoding="utf-8") as config_file:
    config_file.write(content)
    config_file.flush()
    os.fsync(config_file.fileno())

  # Newly created files are owned by root when Decky runs with the root flag.
  # Transfer ownership so the handheld user can still edit their MangoHud
  # configuration normally. Existing files retain their original ownership.
  if not config_existed and owner:
    os.chown(config_path, owner[0], owner[1])
    os.chmod(config_path, 0o644)

  return config_path


def initialize():
  return apply_profile({})
