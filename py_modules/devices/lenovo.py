import decky_plugin
import os
from time import sleep

LENOVO_WMI_PATH = "/sys/class/firmware-attributes/lenovo-wmi-other-0/attributes"

FAST_SUFFIX = "ppt_pl3_fppt"
SLOW_SUFFIX = "ppt_pl2_sppt"
STAPM_SUFFIX = "ppt_pl1_spl"

LENOVO_WMI_FAST_PATH = f"{LENOVO_WMI_PATH}/{FAST_SUFFIX}/current_value"
LENOVO_WMI_SLOW_PATH = f"{LENOVO_WMI_PATH}/{SLOW_SUFFIX}/current_value"
LENOVO_WMI_STAPM_PATH = f"{LENOVO_WMI_PATH}/{STAPM_SUFFIX}/current_value"

# credit:
# https://github.com/mengmeet/PowerControl/blob/main/py_modules/devices/lenovo/lenovo_device.py


PLATFORM_PROFILE_PATH = None

def find_sysdir(prefix: str, name: str) -> str:
  for dir in os.listdir(prefix):
    base_path = os.path.join(prefix, dir)
    if os.path.exists(os.path.join(base_path, "name")):
      with open(os.path.join(base_path, "name"), "r") as f:
        if f.read().strip() == name:
          return base_path
  return None

def get_platform_profile_path():
  global PLATFORM_PROFILE_PATH

  if not PLATFORM_PROFILE_PATH:
    PLATFORM_PROFILE_PATH = find_sysdir("/sys/class/platform-profile", "lenovo-wmi-gamezone")

  return PLATFORM_PROFILE_PATH

def _tdp_write_result(success, values, return_readback):
  """Preserve the legacy bool result unless a caller requests verified values."""
  if return_readback:
    return values if success else None
  return bool(success)


def set_tdp(
  spl,
  sppt=None,
  fppt=None,
  max_retries=3,
  return_readback=False,
):
  """Apply SPL, SPPT and FPPT in Lenovo's Custom profile.

  Current values are checked first. When Custom is already active and all
  three firmware values match, no sysfs writes or profile transitions are
  needed. Otherwise the existing write/read-back/retry path is preserved.

  By default this returns the original bool result. Internal callers may
  request the verified read-back dictionary with return_readback=True; a
  failed write then returns None.
  """
  sppt = spl if sppt is None else sppt
  fppt = sppt if fppt is None else fppt
  targets = clamp_tdp_limits(spl, sppt, fppt)
  if targets is None:
    decky_plugin.logger.error(f"{__name__} Invalid Lenovo TDP limits: {spl}/{sppt}/{fppt}")
    return _tdp_write_result(False, None, return_readback)

  if not supports_wmi_tdp():
    decky_plugin.logger.error(f"{__name__} Lenovo WMI TDP paths not found")
    return _tdp_write_result(False, None, return_readback)

  target_spl, target_sppt, target_fppt = targets
  expected = {
    "spl": target_spl,
    "sppt": target_sppt,
    "fppt": target_fppt,
  }
  decky_plugin.logger.info(
    f"{__name__} Applying Lenovo SPL/SPPT/FPPT {target_spl}/{target_sppt}/{target_fppt} W"
  )

  profile_path = os.path.join(get_platform_profile_path(), "profile")
  try:
    with open(profile_path, "r") as f:
      current_profile = f.read().strip()
  except Exception:
    current_profile = ""

  # Read before any writes. Only skip the writes when the requested limits
  # are already active inside Custom; matching values in another platform
  # profile are not sufficient because the firmware may reapply its defaults.
  current_values = read_current_tdp_values()
  if current_profile == "custom" and all(
    current_values.get(key) == value for key, value in expected.items()
  ):
    decky_plugin.logger.info(
      f"{__name__} Lenovo Custom TDP limits already match; skipping WMI writes"
    )
    return _tdp_write_result(True, current_values, return_readback)

  for attempt in range(max_retries):
    if current_profile != "custom":
      if not set_platform_profile("custom"):
        if attempt < max_retries - 1:
          sleep(0.3 * (attempt + 1))
          continue
        return _tdp_write_result(False, None, return_readback)
      sleep(0.3)

    verified, values = write_and_verify_tdp(
      target_spl, target_sppt, target_fppt
    )
    if verified:
      return _tdp_write_result(True, values, return_readback)

    # Go 2 firmware can silently ignore in-place WMI writes while Custom is
    # already selected. Try the normal write first; only if read-back shows a
    # mismatch, force a real transition away from Custom and back into it.
    if attempt < max_retries - 1 and bounce_back_to_custom():
      sleep(0.3)
      verified, values = write_and_verify_tdp(
        target_spl, target_sppt, target_fppt
      )
      if verified:
        return _tdp_write_result(True, values, return_readback)

    current_profile = "custom"
    if attempt < max_retries - 1:
      delay = 0.3 * (attempt + 1)
      decky_plugin.logger.warning(
        f"{__name__} Lenovo TDP read-back mismatch, retrying in {delay}s "
        f"(attempt {attempt + 1}/{max_retries})"
      )
      sleep(delay)

  decky_plugin.logger.error(
    f"{__name__} Failed to apply Lenovo SPL/SPPT/FPPT "
    f"{target_spl}/{target_sppt}/{target_fppt} W"
  )
  return _tdp_write_result(False, None, return_readback)


def clamp_tdp_limits(spl, sppt, fppt):
  """Clamp each limit to its own firmware range while preserving SPL <= SPPT <= FPPT."""
  limits = {
    STAPM_SUFFIX: get_tdp_limit(STAPM_SUFFIX),
    SLOW_SUFFIX: get_tdp_limit(SLOW_SUFFIX),
    FAST_SUFFIX: get_tdp_limit(FAST_SUFFIX),
  }

  def minimum(suffix):
    return limits[suffix][0] if limits[suffix][0] is not None else 0

  def maximum(suffix):
    return limits[suffix][1]

  def clamp(value, lower, upper):
    value = int(value)
    return max(lower, min(value, upper)) if upper is not None else max(lower, value)

  # SPL must leave room for both boost limits above it.
  spl_max_values = [maximum(s) for s in (STAPM_SUFFIX, SLOW_SUFFIX, FAST_SUFFIX)]
  spl_max = min(v for v in spl_max_values if v is not None) if any(v is not None for v in spl_max_values) else None
  spl_min = minimum(STAPM_SUFFIX)
  if spl_max is not None and spl_min > spl_max:
    return None
  spl = clamp(spl, spl_min, spl_max)

  sppt_min = max(minimum(SLOW_SUFFIX), spl)
  sppt_max_values = [maximum(SLOW_SUFFIX), maximum(FAST_SUFFIX)]
  sppt_max = min(v for v in sppt_max_values if v is not None) if any(v is not None for v in sppt_max_values) else None
  if sppt_max is not None and sppt_min > sppt_max:
    return None
  sppt = clamp(sppt, sppt_min, sppt_max)

  fppt_min = max(minimum(FAST_SUFFIX), sppt)
  fppt_max = maximum(FAST_SUFFIX)
  if fppt_max is not None and fppt_min > fppt_max:
    return None
  fppt = clamp(fppt, fppt_min, fppt_max)
  return spl, sppt, fppt


def write_and_verify_tdp(spl, sppt, fppt):
  """Write in SPL/SPPT/FPPT order and verify each WMI current_value."""
  ok_spl = set_suffix_tdp(spl, STAPM_SUFFIX)
  ok_sppt = set_suffix_tdp(sppt, SLOW_SUFFIX)
  ok_fppt = set_suffix_tdp(fppt, FAST_SUFFIX)
  values = read_current_tdp_values()
  expected = {"spl": spl, "sppt": sppt, "fppt": fppt}
  verified = all(values.get(key) == value for key, value in expected.items())
  if not verified:
    decky_plugin.logger.warning(
      f"{__name__} Lenovo WMI read-back mismatch: got {values}, expected {expected}"
    )
  return ok_spl and ok_sppt and ok_fppt and verified, values


def read_current_tdp_values():
  values = {}
  for key, suffix in (("spl", STAPM_SUFFIX), ("sppt", SLOW_SUFFIX), ("fppt", FAST_SUFFIX)):
    try:
      with open(f"{LENOVO_WMI_PATH}/{suffix}/current_value", "r") as f:
        values[key] = int(f.read().strip())
    except Exception:
      values[key] = None
  return values


def bounce_back_to_custom():
  """Force a Custom-slot re-entry only after a failed direct write."""
  profile_base = get_platform_profile_path()
  if not profile_base:
    return False

  choices_path = os.path.join(profile_base, "choices")
  try:
    with open(choices_path, "r") as f:
      choices = f.read().split()
  except Exception:
    choices = []

  alternate = next(
    (choice for choice in ("low-power", "balanced", "performance") if choice in choices),
    next((choice for choice in choices if choice != "custom"), None)
  )
  if not alternate:
    decky_plugin.logger.error(f"{__name__} No alternate platform profile available for WMI retry")
    return False

  if not set_platform_profile(alternate):
    return False
  sleep(0.2)
  return set_platform_profile("custom")

def supports_wmi_tdp():
  if (
    os.path.exists(LENOVO_WMI_FAST_PATH)
    and os.path.exists(LENOVO_WMI_SLOW_PATH)
    and os.path.exists(LENOVO_WMI_STAPM_PATH)
    and get_platform_profile_path() != None
    and os.path.exists(get_platform_profile_path())
  ):
    return True
  return False

def set_platform_profile(profile: str) -> bool:
  try:
    profile_base = get_platform_profile_path()
    if not profile_base:
      decky_plugin.logger.error(f"{__name__} Platform profile path not found")
      return False
    set_profile_path = os.path.join(profile_base, "profile")
    if os.path.exists(set_profile_path):
      decky_plugin.logger.info(f'setting profile {profile} to path {set_profile_path}')
      with open(set_profile_path, "w") as f:
        f.write(profile)
      return True
    else:
      decky_plugin.logger.error(f"{__name__} Profile path does not exist: {set_profile_path}")
      return False
  except Exception as e:
    decky_plugin.logger.error(f"{__name__} Failed to set platform profile {profile}: {e}")
    return False

def set_suffix_tdp(tdp: int, suffix: str) -> bool:
  suffix_path = f'{LENOVO_WMI_PATH}/{suffix}/current_value'

  try:
    min_tdp, max_tdp = get_tdp_limit(suffix)
    tdp_value = int(tdp)
    if min_tdp is not None:
      tdp_value = max(min_tdp, tdp_value)
    if max_tdp is not None:
      tdp_value = min(max_tdp, tdp_value)

    with open(suffix_path, "w") as f:
      f.write(str(tdp_value))
    decky_plugin.logger.info(f'set {suffix} WMI TDP {tdp_value}')
    return True
  except Exception as e:
    decky_plugin.logger.error(f"{__name__} Failed to write {suffix} TDP: {e}")
    return False


def get_tdp_status():
  """Read back firmware-applied WMI limits and the available per-limit ranges."""
  values = read_current_tdp_values()
  minimum = {}
  maximum = {}
  suffixes = {"spl": STAPM_SUFFIX, "sppt": SLOW_SUFFIX, "fppt": FAST_SUFFIX}
  for key, suffix in suffixes.items():
    try:
      minimum[key], maximum[key] = get_tdp_limit(suffix)
    except Exception:
      minimum[key], maximum[key] = None, None

  profile = None
  try:
    profile_path = os.path.join(get_platform_profile_path(), "profile")
    with open(profile_path, "r") as f:
      profile = f.read().strip()
  except Exception:
    pass

  return {
    "available": all(values.get(key) is not None for key in ("spl", "sppt", "fppt")),
    "values": values,
    "minimum": minimum,
    "maximum": maximum,
    "profile": profile,
  }

def get_tdp_limit(suffix: str):
  min = get_min_tdp(suffix)
  max = get_max_tdp(suffix)

  return [min, max]


def get_tdp_increment(suffix: str):
  """Read the firmware-advertised integer step for a Lenovo TDP attribute."""
  increment_path = f"{LENOVO_WMI_PATH}/{suffix}/scalar_increment"
  try:
    with open(increment_path, "r") as f:
      increment = int(f.read().strip())
    return max(1, increment)
  except (OSError, TypeError, ValueError):
    # Older firmware/driver combinations may not expose scalar_increment.
    # The sysfs interface accepts integer values, so one is the safe fallback.
    return 1


def get_min_tdp(suffix: str):
  min_tdp = None
  if os.path.exists(f"{LENOVO_WMI_PATH}/{suffix}/min_value"):
    with open(f"{LENOVO_WMI_PATH}/{suffix}/min_value", "r") as f:
      min_tdp = int(f.read())
  return min_tdp

def get_max_tdp(suffix: str):
  max_tdp = None
  if os.path.exists(f"{LENOVO_WMI_PATH}/{suffix}/max_value"):
    with open(f"{LENOVO_WMI_PATH}/{suffix}/max_value", "r") as f:
      max_tdp = int(f.read())
  return max_tdp

def invalidate_platform_profile_cache():
  global PLATFORM_PROFILE_PATH
  PLATFORM_PROFILE_PATH = None
  decky_plugin.logger.info(f"{__name__} Invalidated platform profile cache")

def wait_for_wmi_ready(timeout_seconds=10):
  elapsed = 0
  interval = 0.5
  while elapsed < timeout_seconds:
    if supports_wmi_tdp():
      decky_plugin.logger.info(f"{__name__} WMI ready after {elapsed}s")
      return True
    sleep(interval)
    elapsed += interval
  decky_plugin.logger.warning(f"{__name__} WMI not ready after {timeout_seconds}s timeout")
  return False