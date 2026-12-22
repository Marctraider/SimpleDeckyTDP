import decky_plugin
import plugin_timeout
from time import sleep
import advanced_options
from plugin_settings import bootstrap_profile, merge_tdp_profiles, get_tdp_profile, set_setting as persist_setting
from cpu_utils import ScalingDrivers, set_tdp, set_cpb_boost, get_scaling_driver, supports_cpu_boost
from gpu_utils import set_gpu_frequency_range
import power_utils
import charge_limit
import mangohud
import auto_tdp

SCALING_DRIVER = get_scaling_driver()

def set_values_for_game_id(game_id):
  tdp_profile = get_tdp_profile(game_id)
  if tdp_profile:
    set_values_for_tdp_profile(tdp_profile, profile_id=game_id)

PROFILE_APPLY_DOMAINS = frozenset({
  "fps",
  "tdp",
  "gpu",
  "cpu_boost",
  "cpu_power",
})

# Background polling keeps the hardware controls asserted, but does not touch
# MangoHud's user config file or reinitialize the charge-limit subsystem.
POLL_PROFILE_APPLY_DOMAINS = frozenset({
  "tdp",
  "gpu",
  "cpu_boost",
  "cpu_power",
})


def set_values_for_game_id(game_id):
  tdp_profile = get_tdp_profile(game_id)
  if tdp_profile:
    set_values_for_tdp_profile(tdp_profile, profile_id=game_id)


def _cpu_management_enabled():
  manual_cpu_management_enabled = advanced_options.get_setting(
    advanced_options.DefaultSettings.ENABLE_POWER_CONTROL.value
  )
  automatic_cpu_management_enabled = advanced_options.get_setting(
    advanced_options.DefaultSettings.ENABLE_AUTOMATIC_CPU_MANAGEMENT.value
  )
  return bool(
    manual_cpu_management_enabled or automatic_cpu_management_enabled
  )


def apply_cpu_boost_for_tdp_profile(tdp_profile):
  if _cpu_management_enabled():
    set_cpu_boost_for_tdp_profile(tdp_profile)


def apply_cpu_power_controls_for_tdp_profile(tdp_profile):
  manual_cpu_management_enabled = advanced_options.get_setting(
    advanced_options.DefaultSettings.ENABLE_POWER_CONTROL.value
  )
  automatic_cpu_management_enabled = advanced_options.get_setting(
    advanced_options.DefaultSettings.ENABLE_AUTOMATIC_CPU_MANAGEMENT.value
  )

  if not manual_cpu_management_enabled and not automatic_cpu_management_enabled:
    return

  # When manual controls are disabled but automatic CPU management is active,
  # keep the existing recommended governor/EPP defaults.
  profile = (
    tdp_profile
    if manual_cpu_management_enabled
    else power_utils.DEFAULT_CPU_PROFILE
  )
  sleep(0.3)
  set_power_governor_for_tdp_profile(profile)


def set_values_for_tdp_profile(
  tdp_profile,
  set_tdp = True,
  set_gpu = True,
  set_governor = True,
  profile_id = "default",
  retry_auto_tdp = False,
  apply_domains = None
):
  if apply_domains is None:
    # Preserve the full-apply behavior for intentional profile transitions.
    domains = {"fps"}
    if set_tdp:
      domains.add("tdp")
    if set_gpu:
      domains.add("gpu")
    if set_governor:
      domains.update({"cpu_boost", "cpu_power"})
  else:
    domains = set(apply_domains)

  unknown_domains = domains - PROFILE_APPLY_DOMAINS
  if unknown_domains:
    decky_plugin.logger.warning(
      f"{__name__} ignored unknown profile apply domains: {sorted(unknown_domains)}"
    )
    domains &= PROFILE_APPLY_DOMAINS

  # Each subsystem is isolated. A failure in one domain must not prevent the
  # remaining domains from being applied.
  if "fps" in domains:
    try:
      mangohud.apply_profile(tdp_profile)
    except Exception as e:
      decky_plugin.logger.error(f'{__name__} failed to update MangoHud FPS config: {e}')

  if "tdp" in domains:
    auto_tdp_managed_tdp = False
    try:
      auto_tdp_managed_tdp = auto_tdp.configure(
        tdp_profile or {}, profile_id, retry_after_failure=retry_auto_tdp
      )
    except Exception as e:
      decky_plugin.logger.error(f'{__name__} failed to configure Auto TDP: {e}')

    if not auto_tdp_managed_tdp:
      set_tdp_for_tdp_profile(tdp_profile)

  if "gpu" in domains:
    try:
      set_gpu_for_tdp_profile(tdp_profile)
    except Exception as e:
      decky_plugin.logger.error(f'{__name__} failed to apply GPU profile: {e}')

  if "cpu_boost" in domains:
    try:
      apply_cpu_boost_for_tdp_profile(tdp_profile)
    except Exception as e:
      decky_plugin.logger.error(f'{__name__} failed to apply CPU boost profile: {e}')

  if "cpu_power" in domains:
    try:
      apply_cpu_power_controls_for_tdp_profile(tdp_profile)
    except Exception as e:
      decky_plugin.logger.error(f'{__name__} failed to apply CPU power controls: {e}')

def set_power_governor_for_tdp_profile(tdp_profile):
  default_power_governor = power_utils.RECOMMENDED_DEFAULTS.get(SCALING_DRIVER, {}).get('powerGovernor')
  power_controls = tdp_profile.get('powerControls', {}).get(SCALING_DRIVER, {})

  governor = power_controls.get('powerGovernor', default_power_governor)

  if governor:
    power_utils.set_power_governor(governor)

    if governor != power_utils.PowerGovernorOptions.PERFORMANCE.value and (
      SCALING_DRIVER == ScalingDrivers.PSTATE_EPP.value or
      SCALING_DRIVER == ScalingDrivers.INTEL_PSTATE.value
    ):
      # epp cannot be changed when governor is performance
      # this is to handle for all other governor options
      sleep(0.3)
      set_epp_for_tdp_profile(tdp_profile)

def set_epp_for_tdp_profile(tdp_profile):
  default_epp = power_utils.RECOMMENDED_DEFAULTS.get(SCALING_DRIVER).get('epp')
  power_controls = tdp_profile.get('powerControls', {}).get(SCALING_DRIVER, {})

  epp = power_controls.get('epp', default_epp)

  if epp:
    power_utils.set_epp(epp)

def set_cpu_boost_for_tdp_profile(tdp_profile):
  cpu_boost = tdp_profile.get('cpuBoost', True)

  if supports_cpu_boost():
    set_cpb_boost(cpu_boost)

def set_tdp_for_tdp_profile(tdp_profile):
  if tdp_profile.get('tdp'):
    try:
      with plugin_timeout.time_limit(3):
        tdp = int(tdp_profile.get('tdp'))
        sppt_offset = int(tdp_profile.get('spptOffset', 0))
        fppt_offset = int(tdp_profile.get('fpptOffset', 0))
        set_tdp(tdp, tdp + sppt_offset, tdp + fppt_offset)
    except Exception as e:
      decky_plugin.logger.error(f'main#set_tdp_for_tdp_profile timeout {e}')

def set_gpu_for_tdp_profile(tdp_profile):
  gpu_mode = tdp_profile.get('gpuMode')
  fixed_frequency = tdp_profile.get('fixedGpuFrequency')
  min_frequency = tdp_profile.get('minGpuFrequency')
  max_frequency = tdp_profile.get('maxGpuFrequency')


  if gpu_mode:
    try:
      with plugin_timeout.time_limit(3):
        if gpu_mode == 'BATTERY':
          set_gpu_frequency_range(-1, -1)
          return True
        elif gpu_mode == 'BALANCE':
          set_gpu_frequency_range(0, 0)
          return True
        elif gpu_mode == 'FIXED' and fixed_frequency:
          set_gpu_frequency_range(fixed_frequency, fixed_frequency)
          return True
        elif gpu_mode == 'RANGE' and min_frequency and max_frequency:
          set_gpu_frequency_range(min_frequency, max_frequency)
          return True
        return False
    except Exception as e:
      decky_plugin.logger.error(f'main#set_gpu_for_game_id timeout {e}')


def persist_tdp(tdp, sppt_offset, fppt_offset, game_id):
  bootstrap_profile(game_id)
  tdp_profile = {
    f"{game_id}": {
      "tdp": tdp,
      "spptOffset": sppt_offset,
      "fpptOffset": fppt_offset
    }
  }
  merge_tdp_profiles(tdp_profile)

  try:
    with plugin_timeout.time_limit(3):
      tdp_profile = get_tdp_profile(game_id)
      set_values_for_tdp_profile(
        tdp_profile,
        profile_id=game_id,
        retry_auto_tdp=True,
        apply_domains={"tdp"},
      )
  except Exception as e:
    decky_plugin.logger.error(f'{__name__} timeout {e}')


def persist_gpu(minGpuFrequency, maxGpuFrequency, game_id):
  bootstrap_profile(game_id)
  gpu_mode = None

  profile_contents = {}

  if minGpuFrequency == -1 and maxGpuFrequency == -1:
    gpu_mode = 'BATTERY'
  elif minGpuFrequency == 0 and maxGpuFrequency == 0:
    gpu_mode = 'BALANCE'
  elif minGpuFrequency == -1 and maxGpuFrequency == 0:
    gpu_mode = 'PERFORMANCE'
  elif minGpuFrequency == maxGpuFrequency:
    gpu_mode = 'FIXED'
    profile_contents["fixedGpuFrequency"] = maxGpuFrequency
  elif minGpuFrequency < maxGpuFrequency:
    gpu_mode = 'RANGE'
    profile_contents["minGpuFrequency"] = minGpuFrequency
    profile_contents["maxGpuFrequency"] = maxGpuFrequency
  else:
    # invalid, return
    return
  profile_contents['gpuMode'] = gpu_mode

  tdp_profile = {
    f"{game_id}": profile_contents
  }
  merge_tdp_profiles(tdp_profile)

  try:
    with plugin_timeout.time_limit(3):
      set_gpu_frequency_range(minGpuFrequency, maxGpuFrequency)
  except Exception as e:
    decky_plugin.logger.error(f'{__name__} error {e}')
