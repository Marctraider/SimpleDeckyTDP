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

def set_values_for_tdp_profile(
  tdp_profile,
  set_tdp = True,
  set_gpu = True,
  set_governor = True,
  profile_id = "default",
  retry_auto_tdp = False
):
  try:
    mangohud.apply_profile(tdp_profile)
  except Exception as e:
    decky_plugin.logger.error(f'{__name__} failed to update MangoHud FPS config: {e}')

  # "Always use Max TDP on AC power" is an explicit fixed-power mode. Do not
  # let an inherited Auto TDP profile trim the forced-maximum AC profile.
  auto_tdp_profile = tdp_profile or {}
  if (
    str(profile_id).endswith("-ac-power")
    and advanced_options.get_setting(
      advanced_options.DefaultSettings.AC_POWER_PROFILES.value
    )
    and advanced_options.get_setting(
      advanced_options.DefaultSettings.MAX_TDP_ON_AC_POWER.value
    )
  ):
    auto_tdp_profile = {**auto_tdp_profile, "autoTdpEnabled": False}

  auto_tdp_managed_tdp = False
  try:
    auto_tdp_managed_tdp = auto_tdp.configure(
      auto_tdp_profile, profile_id, retry_after_failure=retry_auto_tdp
    )
  except Exception as e:
    decky_plugin.logger.error(f'{__name__} failed to configure Auto TDP: {e}')

  charge_limit.initialize_charge_limit()
  if set_tdp and not auto_tdp_managed_tdp:
    set_tdp_for_tdp_profile(tdp_profile)
  if set_gpu:
    set_gpu_for_tdp_profile(tdp_profile)

  profile = tdp_profile

  manual_cpu_management_enabled = advanced_options.get_setting(
    advanced_options.DefaultSettings.ENABLE_POWER_CONTROL.value
  )

  automatic_cpu_management_enabled = advanced_options.get_setting(
    advanced_options.DefaultSettings.ENABLE_AUTOMATIC_CPU_MANAGEMENT.value
  )

  if not manual_cpu_management_enabled and not automatic_cpu_management_enabled:
    return

  set_cpu_boost_for_tdp_profile(profile)

  # if user has manual CPU controls disabled, use default CPU profile instead
  if not manual_cpu_management_enabled:
    profile = power_utils.DEFAULT_CPU_PROFILE

  if set_governor:
    sleep(0.3)
    set_power_governor_for_tdp_profile(profile)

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
      set_values_for_game_id(game_id)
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
