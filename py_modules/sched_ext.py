"""Read and control CachyOS sched-ext through scx_loader's system D-Bus API.

The frontend never executes system commands. All privileged operations are
restricted to scx_loader's scheduler-switch methods, which perform their own
PolicyKit authorization checks.
"""

import os
import shlex
import subprocess
import threading
import time

BUS_NAME = "org.scx.Loader"
OBJECT_PATH = "/org/scx/Loader"
INTERFACE = "org.scx.Loader"

SCHEDULER_MODES = {
  0: "Auto",
  1: "Gaming",
  2: "Powersave",
  3: "Lowlatency",
  4: "Server",
}
PROFILE_CAPABLE_SCHEDULERS = {
  "scx_bpfland",
  "scx_lavd",
  "scx_p2dq",
  "scx_tickless",
  "scx_cosmos",
}
CACHE_TTL_SECONDS = 60
BUSCTL_TIMEOUT_SECONDS = 5
RECENT_REQUEST_SECONDS = 5

_cache_lock = threading.Lock()
_catalog_cache = {
  "expires_at": 0.0,
  "schedulers": None,
  "modes": {},
}
_last_error = None
_last_requested_target = None
_last_requested_at = 0.0


def _run_busctl(arguments, timeout=BUSCTL_TIMEOUT_SECONDS):
  command = ["busctl", "--system"] + list(arguments)
  try:
    result = subprocess.run(
      command,
      capture_output=True,
      text=True,
      timeout=timeout,
      check=False,
    )
  except FileNotFoundError as error:
    raise RuntimeError("busctl is not installed") from error
  except subprocess.TimeoutExpired as error:
    raise RuntimeError("scx_loader D-Bus request timed out") from error

  if result.returncode != 0:
    message = (result.stderr or result.stdout or "unknown D-Bus error").strip()
    raise RuntimeError(message)

  return (result.stdout or "").strip()


def _get_property(property_name):
  output = _run_busctl([
    "get-property",
    BUS_NAME,
    OBJECT_PATH,
    INTERFACE,
    property_name,
  ])
  values = shlex.split(output)
  if len(values) < 2:
    raise RuntimeError(f"Invalid scx_loader {property_name} response")
  return values[1]


def _get_uint_property(property_name):
  output = _run_busctl([
    "get-property",
    BUS_NAME,
    OBJECT_PATH,
    INTERFACE,
    property_name,
  ])
  values = shlex.split(output)
  if len(values) < 2 or values[0] != "u":
    raise RuntimeError(f"Invalid scx_loader {property_name} response")
  return int(values[1])


def _get_string_array_property(property_name):
  output = _run_busctl([
    "get-property",
    BUS_NAME,
    OBJECT_PATH,
    INTERFACE,
    property_name,
  ])
  values = shlex.split(output)
  if len(values) < 2 or values[0] != "as":
    raise RuntimeError(f"Invalid scx_loader {property_name} response")
  count = int(values[1])
  result = values[2:2 + count]
  if len(result) != count:
    raise RuntimeError(f"Incomplete scx_loader {property_name} response")
  return result


def _get_scheduler_modes(scheduler):
  output = _run_busctl([
    "call",
    BUS_NAME,
    OBJECT_PATH,
    INTERFACE,
    "SchedulerModes",
    "s",
    scheduler,
  ])
  values = shlex.split(output)
  if len(values) < 2 or values[0] != "au":
    raise RuntimeError(f"Invalid scheduler mode response for {scheduler}")
  count = int(values[1])
  modes = [int(value) for value in values[2:2 + count]]
  if len(modes) != count:
    raise RuntimeError(f"Incomplete scheduler mode response for {scheduler}")
  return [mode for mode in modes if mode in SCHEDULER_MODES]


def _get_catalog(force_refresh=False):
  now = time.monotonic()
  with _cache_lock:
    if (
      not force_refresh
      and _catalog_cache["schedulers"] is not None
      and now < _catalog_cache["expires_at"]
    ):
      return (
        list(_catalog_cache["schedulers"]),
        {key: list(value) for key, value in _catalog_cache["modes"].items()},
      )

  schedulers = _get_string_array_property("SupportedSchedulers")
  if not schedulers:
    raise RuntimeError("scx_loader did not report any supported schedulers")

  modes = {}
  for scheduler in schedulers:
    try:
      modes[scheduler] = _get_scheduler_modes(scheduler)
    except Exception:
      # Older scx_loader versions do not expose SchedulerModes. CachyOS'
      # scx-manager uses these same profile-capable scheduler families.
      modes[scheduler] = (
        list(SCHEDULER_MODES.keys())
        if scheduler in PROFILE_CAPABLE_SCHEDULERS
        else [0]
      )
    if 0 not in modes[scheduler]:
      modes[scheduler].insert(0, 0)

  with _cache_lock:
    _catalog_cache["expires_at"] = now + CACHE_TTL_SECONDS
    _catalog_cache["schedulers"] = list(schedulers)
    _catalog_cache["modes"] = {
      key: list(value) for key, value in modes.items()
    }

  return schedulers, modes


def _read_sysfs(path):
  try:
    with open(path, "r", encoding="utf-8") as stream:
      return stream.read().strip() or None
  except OSError:
    return None


def _normalize_scheduler_name(name):
  if not name or name == "unknown":
    return None
  normalized = name.strip().split("/")[-1].lower()
  if normalized.startswith("scx_"):
    normalized = normalized[4:]
  return normalized


def _scheduler_names_match(left, right):
  return (
    _normalize_scheduler_name(left) is not None
    and _normalize_scheduler_name(left) == _normalize_scheduler_name(right)
  )


def get_info():
  """Return scx_loader's state and the kernel's independently reported state."""
  kernel_state = _read_sysfs("/sys/kernel/sched_ext/state") or "unavailable"
  kernel_scheduler = _read_sysfs("/sys/kernel/sched_ext/root/ops")

  try:
    schedulers, scheduler_modes = _get_catalog()
    current_scheduler = _get_property("CurrentScheduler")
    current_mode = _get_uint_property("SchedulerMode")
    default_scheduler = _get_property("DefaultScheduler")
    default_mode = _get_uint_property("DefaultMode")

    kernel_enabled = kernel_state.lower() == "enabled"
    kernel_matches_loader = (
      kernel_enabled
      and _scheduler_names_match(kernel_scheduler, current_scheduler)
    )

    return {
      "available": True,
      "error": None,
      "supportedSchedulers": schedulers,
      "schedulerModes": scheduler_modes,
      "currentScheduler": current_scheduler,
      "currentMode": current_mode,
      "currentModeLabel": SCHEDULER_MODES.get(current_mode, "Unknown"),
      "defaultScheduler": default_scheduler,
      "defaultMode": default_mode,
      "defaultModeLabel": SCHEDULER_MODES.get(default_mode, "Unknown"),
      "kernelState": kernel_state,
      "kernelScheduler": kernel_scheduler,
      "kernelEnabled": kernel_enabled,
      "kernelMatchesLoader": kernel_matches_loader,
      "lastApplyError": _last_error,
    }
  except Exception as error:
    return {
      "available": False,
      "error": str(error),
      "supportedSchedulers": [],
      "schedulerModes": {},
      "currentScheduler": "unknown",
      "currentMode": 0,
      "currentModeLabel": SCHEDULER_MODES[0],
      "defaultScheduler": "unknown",
      "defaultMode": 0,
      "defaultModeLabel": SCHEDULER_MODES[0],
      "kernelState": kernel_state,
      "kernelScheduler": kernel_scheduler,
      "kernelEnabled": kernel_state.lower() == "enabled",
      "kernelMatchesLoader": False,
      "lastApplyError": _last_error,
    }


def _switch_scheduler(scheduler, mode):
  _run_busctl([
    "call",
    BUS_NAME,
    OBJECT_PATH,
    INTERFACE,
    "SwitchScheduler",
    "su",
    scheduler,
    str(int(mode)),
  ])


def _stop_scheduler():
  _run_busctl([
    "call",
    BUS_NAME,
    OBJECT_PATH,
    INTERFACE,
    "StopScheduler",
  ])


def apply_profile(profile):
  """Apply one global AC/DC scheduler selection using scx_loader.

  "system" means restore scx_loader's configured default. It deliberately
  does not edit /etc/scx_loader.toml; the plugin's AC/DC preferences live in
  Decky's settings and are re-applied when the active power source changes.
  """
  global _last_error, _last_requested_target, _last_requested_at

  profile = profile or {}
  scheduler = profile.get("scheduler", "system")
  try:
    mode = int(profile.get("mode", 0))
  except (TypeError, ValueError):
    raise ValueError("Invalid sched-ext scheduler profile")

  if mode not in SCHEDULER_MODES:
    raise ValueError("Unsupported sched-ext scheduler profile")

  info = get_info()
  if not info["available"]:
    raise RuntimeError(info["error"] or "scx_loader is not available")

  if scheduler == "system":
    target_scheduler = info["defaultScheduler"]
    target_mode = info["defaultMode"]
    target_exists = target_scheduler != "unknown"
  else:
    if scheduler not in info["supportedSchedulers"]:
      raise ValueError(f"Scheduler is not supported by scx_loader: {scheduler}")
    allowed_modes = info["schedulerModes"].get(scheduler, [0])
    if mode not in allowed_modes:
      raise ValueError(
        f"{SCHEDULER_MODES[mode]} is not configured for {scheduler}"
      )
    target_scheduler = scheduler
    target_mode = mode
    target_exists = True

  # Do not stop/restart a scheduler when the requested power-profile choice
  # is already active. This also makes game-only profile transitions harmless.
  if target_exists:
    already_applied = (
      info["kernelEnabled"]
      and info["kernelMatchesLoader"]
      and _scheduler_names_match(info["currentScheduler"], target_scheduler)
      and info["currentMode"] == target_mode
    )
  else:
    already_applied = (
      not info["kernelEnabled"]
      and info["currentScheduler"] == "unknown"
    )

  if already_applied:
    _last_error = None
    _last_requested_target = (scheduler, mode)
    _last_requested_at = time.monotonic()
    return {
      "success": True,
      "changed": False,
      "message": "The requested sched-ext scheduler profile is already active.",
    }

  requested_target = (scheduler, mode)
  now = time.monotonic()
  if (
    requested_target == _last_requested_target
    and now - _last_requested_at < RECENT_REQUEST_SECONDS
  ):
    return {
      "success": True,
      "changed": False,
      "message": "The scheduler switch was already requested.",
    }

  try:
    if target_exists:
      _switch_scheduler(target_scheduler, target_mode)
    elif info["currentScheduler"] != "unknown":
      _stop_scheduler()
    elif info["kernelEnabled"]:
      raise RuntimeError(
        "A scheduler is running outside scx_loader control and no system "
        "default scheduler is configured; refusing to stop it blindly."
      )

    _last_error = None
    _last_requested_target = requested_target
    _last_requested_at = now
    return {
      "success": True,
      "changed": True,
      "message": (
        "Scheduler switch requested; the running kernel scheduler is "
        "verified separately in the status row."
      ),
    }
  except Exception as error:
    _last_error = str(error)
    _last_requested_target = None
    decky_plugin_error = _last_error
    raise RuntimeError(decky_plugin_error) from error
