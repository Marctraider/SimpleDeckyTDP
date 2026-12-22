import glob
import os
import pwd
import re
import stat
import shutil
import tempfile
import time

import decky_plugin

DEFAULT_FPS_LIMIT = 60
DEFAULT_FPS_LIMIT_METHOD = "late"
MANAGED_HEADER = "# Managed by SimpleDeckyTDP: FPS limiter"
AUTO_TDP_HEADER = "# Managed by SimpleDeckyTDP: Auto TDP telemetry"
MANGOAPP_LOG_BEGIN = "# BEGIN SimpleDeckyTDP Auto TDP telemetry"
MANGOAPP_LOG_END = "# END SimpleDeckyTDP Auto TDP telemetry"
MANGOAPP_LOG_INTERVAL_MS = 115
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


def find_mangoapp_config():
  """Find the config file used by the running Gamescope mangoapp process."""
  mangoapp_owners = []

  try:
    with os.scandir("/proc") as processes:
      for process in processes:
        if not process.name.isdigit():
          continue
        process_dir = process.path
        try:
          with open(os.path.join(process_dir, "comm"), "r", encoding="utf-8") as stream:
            if stream.read().strip() != "mangoapp":
              continue

          process_stat = os.stat(process_dir)
          owner = (process_stat.st_uid, process_stat.st_gid)
          mangoapp_owners.append(owner)

          with open(os.path.join(process_dir, "environ"), "rb") as stream:
            environment = stream.read()
          for entry in environment.split(b"\0"):
            if not entry.startswith(b"MANGOHUD_CONFIGFILE="):
              continue
            config_path = entry.split(b"=", 1)[1].decode("utf-8", errors="replace")
            if config_path and os.path.isfile(config_path):
              return config_path, owner
        except OSError:
          continue
  except OSError:
    return None, None

  # Steam may expose its temporary config only via /tmp rather than the
  # mangoapp environment. Only use this fallback while mangoapp is running.
  if not mangoapp_owners:
    return None, None

  candidates = []
  for config_path in glob.glob("/tmp/mangohud.*"):
    try:
      stat = os.stat(config_path)
      if os.path.isfile(config_path):
        candidates.append((stat.st_mtime, config_path, (stat.st_uid, stat.st_gid)))
    except OSError:
      continue

  if not candidates:
    return None, mangoapp_owners[0]
  _mtime, config_path, owner = max(candidates)
  return config_path, owner


def _strip_mangoapp_logging_block(content):
  lines = []
  inside_block = False
  for line in content.splitlines():
    if line.strip() == MANGOAPP_LOG_BEGIN:
      inside_block = True
      continue
    if line.strip() == MANGOAPP_LOG_END:
      inside_block = False
      continue
    if not inside_block:
      lines.append(line)
  return "\n".join(lines)


def _write_mangoapp_config(config_path, content):
  # Keep the existing inode: mangoapp watches its config file for IN_MODIFY.
  with open(config_path, "w", encoding="utf-8") as stream:
    stream.write(content)
    stream.flush()
    os.fsync(stream.fileno())


def enable_mangoapp_logging(log_dir=None, interval_ms=MANGOAPP_LOG_INTERVAL_MS):
  """Enable CSV logging in the config that Gamescope's mangoapp actually uses.

  This is the mangoapp integration used by DeckyTDPTuner: configure
  autostart_log in Steam's live MANGOHUD_CONFIGFILE rather than depending on
  a per-game MangoHud control socket.
  """
  config_path, owner = find_mangoapp_config()
  if not config_path:
    return None

  log_dir = log_dir or get_log_directory()
  _ensure_directory(log_dir, owner)
  if owner and os.geteuid() == 0:
    try:
      os.chown(log_dir, owner[0], owner[1])
      os.chmod(log_dir, 0o755)
    except OSError:
      pass

  try:
    with open(config_path, "r", encoding="utf-8") as stream:
      existing = stream.read()

    block = (
      f"{MANGOAPP_LOG_BEGIN}\n"
      f"output_folder={log_dir}\n"
      "autostart_log=1\n"
      f"log_interval={int(interval_ms)}\n"
      f"{MANGOAPP_LOG_END}\n"
    )
    base = _strip_mangoapp_logging_block(existing).rstrip("\n")
    updated = (base + "\n\n" if base else "") + block
    if updated != existing:
      _write_mangoapp_config(config_path, updated)
      decky_plugin.logger.info(
        f"Auto TDP enabled CSV logging in Gamescope mangoapp config: {config_path}"
      )
    return config_path
  except (OSError, UnicodeError) as error:
    decky_plugin.logger.warning(
      f"Auto TDP could not update Gamescope mangoapp config {config_path}: {error}"
    )
    return None


def disable_mangoapp_logging(config_path=None):
  """Remove SimpleDeckyTDP's autostart block from the mangoapp config."""
  if not config_path:
    config_path, _owner = find_mangoapp_config()
  if not config_path:
    return False

  try:
    with open(config_path, "r", encoding="utf-8") as stream:
      existing = stream.read()
    updated = _strip_mangoapp_logging_block(existing).rstrip("\n")
    if existing.endswith("\n") and updated:
      updated += "\n"
    if updated != existing:
      _write_mangoapp_config(config_path, updated)
    return True
  except (OSError, UnicodeError) as error:
    decky_plugin.logger.warning(
      f"Auto TDP could not remove mangoapp logging config {config_path}: {error}"
    )
    return False

def cleanup_logs(active_path=None):
  """Keep the Auto TDP CSV directory bounded by age, size and file count.

  The currently-written CSV is excluded. MangoHud rotates that file every
  six hours via log_duration, so at most one bounded active file is retained.
  """
  log_dir = get_log_directory()
  active_path = os.path.abspath(active_path) if active_path else None
  now = time.time()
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


def _write_mangohud_config_atomically(config_path, content, owner=None):
  """Replace MangoHud.conf atomically without exposing a truncated file.

  Resolve the path first so a user-config symlink remains intact and its target
  is replaced. MangoHud's injected overlay reads this file during startup (or
  when explicitly reloaded); unlike Gamescope mangoapp's live config, it does
  not need this file's inode to remain unchanged.
  """
  target_path = os.path.realpath(config_path)
  config_dir = os.path.dirname(target_path)
  basename = os.path.basename(target_path)

  try:
    existing_stat = os.stat(target_path)
  except FileNotFoundError:
    existing_stat = None

  descriptor, temporary_path = tempfile.mkstemp(
    prefix=f".{basename}.",
    suffix=".tmp",
    dir=config_dir,
  )

  try:
    with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
      stream.write(content)
      stream.flush()
      os.fsync(stream.fileno())

    if existing_stat is not None:
      if os.geteuid() == 0:
        os.chown(temporary_path, existing_stat.st_uid, existing_stat.st_gid)
      os.chmod(temporary_path, stat.S_IMODE(existing_stat.st_mode))
    else:
      if owner and os.geteuid() == 0:
        os.chown(temporary_path, owner[0], owner[1])
      os.chmod(temporary_path, 0o644)

    os.replace(temporary_path, target_path)

    # Make the directory entry update durable as well as the file contents.
    directory_fd = os.open(config_dir, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    try:
      os.fsync(directory_fd)
    finally:
      os.close(directory_fd)
  except Exception:
    try:
      os.unlink(temporary_path)
    except OSError:
      pass
    raise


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
  except FileNotFoundError:
    existing_content = ""

  lines = existing_content.splitlines()
  # Remove only the legacy telemetry section from older plugin versions.
  # Preserve unrelated user MangoHud control and logging settings.
  preserved_lines = []
  skip_legacy_lines = 0
  for line in lines:
    if line.strip() == AUTO_TDP_HEADER:
      skip_legacy_lines = 4
      continue
    if skip_legacy_lines:
      skip_legacy_lines -= 1
      continue
    if (
      not _is_active_option(line, "fps_limit")
      and not _is_active_option(line, "fps_limit_method")
      and not _is_active_flag(line, "no_display")
      and line.strip() != MANAGED_HEADER
    ):
      preserved_lines.append(line)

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

  _write_mangohud_config_atomically(
    config_path,
    content,
    owner=owner,
  )

  return config_path


def reset_plugin_configuration():
  """Remove SimpleDeckyTDP-owned MangoHud settings and Auto TDP log files.

  Unrelated user MangoHud directives are deliberately retained. The live
  Gamescope mangoapp config is Steam-managed, so only our marked telemetry
  block is removed from it.
  """
  errors = []

  try:
    # Steam may leave generated /tmp/mangohud.* configs behind after a game
    # exits. Remove our marked block from those files as well as the live one.
    candidates = set(glob.glob("/tmp/mangohud.*"))
    live_config, _owner = find_mangoapp_config()
    if live_config:
      candidates.add(live_config)
    for config_path in candidates:
      disable_mangoapp_logging(config_path)
  except Exception as error:
    errors.append(f"mangoapp logging config: {error}")
    decky_plugin.logger.warning(
      f"Could not remove Auto TDP mangoapp config block: {error}"
    )

  try:
    config_path = get_config_path()
    try:
      with open(config_path, "r", encoding="utf-8") as stream:
        existing = stream.read()
    except FileNotFoundError:
      existing = ""

    lines = existing.splitlines()
    has_managed_block = any(
      line.strip() == MANAGED_HEADER for line in lines
    )
    if has_managed_block:
      # apply_profile writes these three managed directives alongside the
      # marker. Only remove them when the marker proves plugin ownership.
      preserved = [
        line for line in lines
        if (
          line.strip() != MANAGED_HEADER
          and not _is_active_flag(line, "no_display")
          and not _is_active_option(line, "fps_limit")
          and not _is_active_option(line, "fps_limit_method")
        )
      ]
      updated = "\n".join(preserved).rstrip()
      if existing.endswith("\n") and updated:
        updated += "\n"

      if updated != existing:
        if not updated.strip():
          if os.path.islink(config_path):
            # Preserve the user's symlink while clearing its target.
            _write_mangohud_config_atomically(
              config_path,
              "",
              owner=_target_user_owner(),
            )
          else:
            os.remove(config_path)
        else:
          _write_mangohud_config_atomically(
            config_path,
            updated,
            owner=_target_user_owner(),
          )
  except FileNotFoundError:
    pass
  except Exception as error:
    errors.append(f"MangoHud.conf: {error}")
    decky_plugin.logger.warning(
      f"Could not remove SimpleDeckyTDP FPS config: {error}"
    )

  try:
    log_directory = get_log_directory()
    if os.path.isdir(log_directory):
      shutil.rmtree(log_directory)
  except Exception as error:
    errors.append(f"Auto TDP logs: {error}")
    decky_plugin.logger.warning(
      f"Could not remove Auto TDP log directory: {error}"
    )

  return not errors


def initialize():
  return apply_profile({})
