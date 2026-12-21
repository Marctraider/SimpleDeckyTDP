import os
import pwd
import re
import socket

import decky_plugin

DEFAULT_FPS_LIMIT = 60
DEFAULT_FPS_LIMIT_METHOD = "late"
MANAGED_HEADER = "# Managed by SimpleDeckyTDP: FPS limiter"
AUTO_TDP_HEADER = "# Managed by SimpleDeckyTDP: Auto TDP telemetry"
AUTO_TDP_CONTROL = "control=SimpleDeckyTDP-%p"
AUTO_TDP_LOG_INTERVAL = "log_interval=250"
# Rotate long-running CSV sessions every six hours. Auto TDP detects the
# logger's stop and starts a fresh CSV without interrupting the controller.
AUTO_TDP_LOG_DURATION_SECONDS = 6 * 60 * 60
AUTO_TDP_LOG_DURATION = f"log_duration={AUTO_TDP_LOG_DURATION_SECONDS}"
MAX_LOG_AGE_SECONDS = 14 * 24 * 60 * 60
MAX_LOG_DIRECTORY_BYTES = 256 * 1024 * 1024
MAX_LOG_FILES = 80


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


def get_log_directory():
  return os.path.join(os.path.dirname(get_config_path()), "auto-tdp-logs")


def get_control_sockets():
  """Return SimpleDeckyTDP MangoHud abstract control-socket names."""
  prefix = "@SimpleDeckyTDP-"
  names = []
  try:
    with open("/proc/net/unix", "r", encoding="utf-8") as stream:
      next(stream, None)
      for line in stream:
        fields = line.rstrip().split(maxsplit=7)
        if len(fields) == 8 and fields[7].startswith(prefix):
          names.append(fields[7])
  except OSError:
    return []
  return names


def send_logging_command(socket_name, enabled):
  """Control classic MangoHud logging through its abstract Unix socket."""
  command = b":logging=1;" if enabled else b":logging=0;"
  client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
  client.settimeout(0.5)
  try:
    client.connect("\0" + socket_name.lstrip("@"))
    client.sendall(command)
    return True
  except OSError:
    return False
  finally:
    client.close()


def set_logging(enabled):
  """Start or stop logging on every configured MangoHud instance."""
  return sum(
    1 for name in get_control_sockets()
    if send_logging_command(name, enabled)
  )


def cleanup_logs(active_path=None):
  """Keep the Auto TDP CSV directory bounded by age, size and file count.

  The currently-written CSV is excluded. MangoHud rotates that file every
  six hours via log_duration, so at most one bounded active file is retained.
  """
  log_dir = get_log_directory()
  active_path = os.path.abspath(active_path) if active_path else None
  now = __import__("time").time()
  cutoff = now - MAX_LOG_AGE_SECONDS

  try:
    entries = []
    with os.scandir(log_dir) as directory:
      for entry in directory:
        if (
          not entry.name.lower().endswith(".csv")
          or not entry.is_file(follow_symlinks=False)
        ):
          continue
        try:
          stat = entry.stat(follow_symlinks=False)
        except OSError:
          continue
        entries.append({
          "path": os.path.abspath(entry.path),
          "mtime": stat.st_mtime,
          "size": stat.st_size,
        })
  except OSError:
    return 0

  removed = 0
  retained = []
  for item in entries:
    if item["path"] != active_path and item["mtime"] < cutoff:
      try:
        os.unlink(item["path"])
        removed += 1
        continue
      except OSError:
        pass
    retained.append(item)

  total_bytes = sum(item["size"] for item in retained)
  retained_count = len(retained)
  for item in sorted(retained, key=lambda value: value["mtime"]):
    if (
      total_bytes <= MAX_LOG_DIRECTORY_BYTES
      and retained_count <= MAX_LOG_FILES
    ):
      break
    if item["path"] == active_path:
      continue
    try:
      os.unlink(item["path"])
      total_bytes -= item["size"]
      retained_count -= 1
      removed += 1
    except OSError:
      continue

  if removed:
    decky_plugin.logger.info(
      f"Auto TDP removed {removed} old/excess MangoHud CSV log file(s)"
    )
  return removed


def find_latest_log(after_timestamp=0):
  """Return the newest CSV created/updated after Auto TDP logging began."""
  log_dir = get_log_directory()
  try:
    candidates = []
    for name in os.listdir(log_dir):
      lower_name = name.lower()
      if not lower_name.endswith(".csv") or lower_name.endswith("_summary.csv"):
        continue
      path = os.path.join(log_dir, name)
      try:
        if os.path.isfile(path) and os.path.getmtime(path) >= after_timestamp:
          candidates.append((os.path.getmtime(path), path))
      except OSError:
        continue
    return max(candidates)[1] if candidates else None
  except OSError:
    return None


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
  log_dir = get_log_directory()
  _ensure_directory(log_dir, owner)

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
    and not _is_active_option(line, "control")
    and not _is_active_option(line, "log_interval")
    and not _is_active_option(line, "log_duration")
    and not _is_active_option(line, "output_folder")
    and line.strip() != MANAGED_HEADER
    and line.strip() != AUTO_TDP_HEADER
  ]

  content = "\n".join(preserved_lines).rstrip()
  if content:
    content += "\n\n"
  content += (
    f"{MANAGED_HEADER}\n"
    "no_display\n"
    f"fps_limit={fps_limit}\n"
    f"fps_limit_method={method}\n"
    f"{AUTO_TDP_HEADER}\n"
    f"{AUTO_TDP_CONTROL}\n"
    f"{AUTO_TDP_LOG_INTERVAL}\n"
    f"{AUTO_TDP_LOG_DURATION}\n"
    f"output_folder={log_dir}\n"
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
