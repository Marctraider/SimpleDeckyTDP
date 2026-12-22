import ac_power
import decky_plugin
import plugin_update
import plugin_timeout
import advanced_options
import power_utils
import cpu_utils
import os
from plugin_settings import merge_tdp_profiles, get_saved_settings, get_tdp_profile, per_game_profiles_enabled, set_setting as persist_setting
from gpu_utils import get_gpu_frequency_range
import plugin_utils
import steam_info
import device_utils
from devices import lenovo
import charge_limit
import mangohud
import auto_tdp
import sched_ext
import i18n

class Plugin:

  async def log_info(self, info):
    decky_plugin.logger.info(info)

  async def is_steam_running(self):
    return steam_info.is_steam_running()

  async def get_power_control_info(self):
    response = {
      'powerControlsEnabled': False,
      'supportsEpp': False,
      "eppOptions": [],
      "powerGovernorOptions": [],
      "scalingDriver": '',
      'supportsCpuBoost': False,
      'deviceName': ''
    }
    try:
      with plugin_timeout.time_limit(5):
        pstate_status = cpu_utils.get_pstate_status()
        if pstate_status == 'passive' and device_utils.is_intel():
          cpu_utils.set_pstate_active()
          pstate_status = cpu_utils.get_pstate_status()
        response['pstateStatus'] = (
          pstate_status if isinstance(pstate_status, str) else None
        )

        response['deviceName'] = device_utils.get_device_name()
        response['scalingDriver'] = cpu_utils.get_scaling_driver()
        response['supportsCpuBoost'] = cpu_utils.supports_cpu_boost()
        response['powerControlsEnabled'] = power_utils.power_controls_enabled()
        response['eppOptions'] = power_utils.get_available_epp_options()
        response['powerGovernorOptions'] = power_utils.get_available_governor_options()
        response['supportsEpp'] = bool(response['eppOptions'])
    except Exception as e:
      decky_plugin.logger.error(f'{__name__} get_power_control_info {e}')
    return response

  async def get_current_epp(self):
    try:
      with plugin_timeout.time_limit(2):
        return power_utils.get_current_epp()
    except Exception as e:
      decky_plugin.logger.error(f'{__name__} get_current_epp {e}')
      return None

  async def get_current_power_governor(self):
    try:
      with plugin_timeout.time_limit(2):
        return power_utils.get_current_power_governor()
    except Exception as e:
      decky_plugin.logger.error(f'{__name__} get_current_power_governor {e}')
      return None


  async def get_sched_ext_info(self):
    return sched_ext.get_info()

  async def apply_sched_ext_profile(self, powerProfileId):
    if powerProfileId not in ('ac', 'dc'):
      return {'success': False, 'error': 'Invalid AC/DC scheduler profile'}

    settings = get_saved_settings()
    profiles = settings.get('schedExtProfiles', {})
    profile = profiles.get(powerProfileId, {
      'scheduler': 'system',
      'mode': 0,
    })

    try:
      result = sched_ext.apply_profile(profile)
      decky_plugin.logger.info(
        f"Applied sched-ext {powerProfileId.upper()} profile: "
        f"{profile.get('scheduler', 'system')} / {profile.get('mode', 0)} "
        f"({result.get('message', 'requested')})"
      )
      return result
    except Exception as e:
      decky_plugin.logger.error(
        f'{__name__} failed to apply sched-ext {powerProfileId.upper()} profile: {e}'
      )
      return {'success': False, 'error': str(e)}


  async def get_settings(self):
    try:
      settings = get_saved_settings()

      # Seed CPU defaults only when no default profile exists (clean install).
      # Existing profiles and their explicitly saved CPU settings are preserved.
      if not settings.get('tdpProfiles', {}).get('default'):
        merge_tdp_profiles({
          'default': {
            'cpuBoost': True,
            'powerControls': {
              'amd-pstate-epp': {
                'powerGovernor': 'powersave',
                'epp': 'balance_performance'
              }
            }
          }
        })
        settings = get_saved_settings()

      try:
        with plugin_timeout.time_limit(5):
          settings['advancedOptions'] = advanced_options.get_advanced_options()

          settings['supportsCustomAcPowerManagement'] = ac_power.supports_custom_ac_power_management()
          settings['supportsAutoTdp'] = device_utils.is_legion_go_2()
          settings['cpuVendor'] = device_utils.get_cpu_manufacturer()

          if device_utils.is_intel():
            # hardcode min/max TDP values for Intel
            min_tdp, max_tdp = cpu_utils.get_intel_tdp_limits()
            settings['maxTdp'] = max_tdp
            settings['minTdp'] = min_tdp
          else:
            # firmware-declared per-device TDP range (e.g. Lenovo Legion WMI).
            # setdefault so a user's saved custom range is not overwritten.
            tdp_range = cpu_utils.get_default_tdp_range()
            if tdp_range:
              dev_min, dev_max = tdp_range
              settings.setdefault('minTdp', dev_min)
              settings.setdefault('maxTdp', dev_max)

          gpu_min, gpu_max = get_gpu_frequency_range()
          if (gpu_min and gpu_max):
            settings['minGpuFrequency'] = gpu_min
            settings['maxGpuFrequency'] = gpu_max
      except Exception as e:
        decky_plugin.logger.error(f"main#get_settings failed to get info {e}")

      settings['systemLanguage'] = i18n.get_steam_lang()
      settings['pluginVersionNum'] = f'{decky_plugin.DECKY_PLUGIN_VERSION}'
      return settings
    except Exception as e:
      decky_plugin.logger.error(f"get_settings failed to get settings {e}")

  async def set_setting(self, name: str, value):
    try:
      if name == "advanced":
        advanced_options.handle_advanced_option_change(value)

      return persist_setting(name, value)
    except Exception as e:
      decky_plugin.logger.error(f"error failed to set_setting {name}={value} {e}")

  async def set_values_for_game_id(self, gameId):
    plugin_utils.set_values_for_game_id(gameId)
  
  async def persist_tdp(self, tdp, spptOffset, fpptOffset, gameId):
    plugin_utils.persist_tdp(tdp, spptOffset, fpptOffset, gameId)

  async def get_lenovo_tdp_status(self):
    return lenovo.get_tdp_status()

  async def get_auto_tdp_status(self):
    return auto_tdp.get_status()

  async def persist_gpu(self, minGpuFrequency, maxGpuFrequency, gameId):
    plugin_utils.persist_gpu(minGpuFrequency, maxGpuFrequency, gameId)

  async def set_power_governor(self, powerGovernorInfo, gameId):
    scaling_driver = powerGovernorInfo.get('scalingDriver')
    powerGovernor = powerGovernorInfo.get('powerGovernor')

    tdp_profiles = {
      f'{gameId}': {
        'powerControls': {
          f'{scaling_driver}': {
            'powerGovernor': powerGovernor
          }
        }
      }
    }
    merge_tdp_profiles(tdp_profiles)

    tdp_profile = get_tdp_profile(gameId)
    if tdp_profile:
      plugin_utils.set_power_governor_for_tdp_profile(tdp_profile)

  async def set_epp(self, eppInfo, gameId):
    scaling_driver = eppInfo.get('scalingDriver')
    epp = eppInfo.get('epp')

    tdp_profiles = {
      f'{gameId}': {
        'powerControls': {
          f'{scaling_driver}': {
            'epp': epp
          }
        }
      }
    }
    merge_tdp_profiles(tdp_profiles)

    tdp_profile = get_tdp_profile(gameId)
    if tdp_profile and scaling_driver and epp:
      plugin_utils.set_epp_for_tdp_profile(tdp_profile)

  async def on_resume(self):
    decky_plugin.logger.info(f'main#on_resume started')
    if device_utils.is_legion_go():
      lenovo.invalidate_platform_profile_cache()
      lenovo.wait_for_wmi_ready(timeout_seconds=10)
    auto_tdp.resume()
    decky_plugin.logger.info(f'main#on_resume complete')

  async def persist_cpu_boost(self, cpuBoost, gameId):
    tdp_profiles = {
      f'{gameId}': {
        'cpuBoost': cpuBoost
      }
    }
    merge_tdp_profiles(tdp_profiles)

    tdp_profile = get_tdp_profile(gameId)
    try:
      with plugin_timeout.time_limit(3):
        plugin_utils.apply_cpu_boost_for_tdp_profile(tdp_profile)
    except Exception as e:
      decky_plugin.logger.error(f'{__name__} failed to apply CPU boost: {e}')
  
  async def get_latest_version_num(self):
    return plugin_update.get_latest_version()

  async def poll_tdp(self, currentGameId: str):
    # The frontend passes the resolved active profile ID ("default" when
    # per-game profiles are disabled), so no persisted-setting lookup is
    # needed here.
    profile_id = currentGameId or 'default'
    tdp_profile = get_tdp_profile(profile_id) or get_tdp_profile('default')

    try:
      with plugin_timeout.time_limit(3):
        plugin_utils.set_values_for_tdp_profile(
          tdp_profile,
          profile_id=profile_id,
          apply_domains=plugin_utils.POLL_PROFILE_APPLY_DOMAINS,
        )
    except Exception as e:
      decky_plugin.logger.error(f'main#poll_tdp file timeout {e}')
      return False

    return True      

  async def save_tdp(self, tdpProfiles, currentGameId, advanced, applyDomains=None):
    try:
      merge_tdp_profiles(tdpProfiles)
      persist_setting('advanced', advanced)

      # The frontend passes the resolved active profile ID.
      profile_id = currentGameId or 'default'
      tdp_profile = get_tdp_profile(profile_id) or get_tdp_profile('default')

      try:
        with plugin_timeout.time_limit(3):
          plugin_utils.set_values_for_tdp_profile(
            tdp_profile,
            profile_id=profile_id,
            retry_auto_tdp=True,
            apply_domains=applyDomains,
          )
      except Exception as e:
        decky_plugin.logger.error(f'main#save_tdp file timeout {e}')

    except Exception as e:
      decky_plugin.logger.error(e)

  async def set_max_tdp(self):
    if auto_tdp.owns_tdp():
      # Preserve the temporary max-TDP behavior for game profile changes.
      # The frontend will reapply the active profile after its configured delay.
      decky_plugin.logger.info("Pausing Auto TDP for a temporary game-profile max TDP override")
      auto_tdp.deactivate_for_manual_write()
    settings = get_saved_settings()
    max_tdp = settings.get('maxTdp')
    if not isinstance(max_tdp, (int, float)) or max_tdp <= 0:
      # get_settings() supplies firmware defaults to the UI without forcing
      # them into settings.json. Resolve the same firmware ceiling here so
      # Max TDP on Resume/Profile Change also works on a clean install.
      if device_utils.is_intel():
        _minimum, max_tdp = cpu_utils.get_intel_tdp_limits()
      else:
        device_range = cpu_utils.get_default_tdp_range()
        max_tdp = device_range[1] if device_range else None

    if isinstance(max_tdp, (int, float)) and max_tdp > 0:
      cpu_utils.set_tdp(max_tdp)

  async def ota_update(self):
    # trigger ota update
    try:
      with plugin_timeout.time_limit(15):
        return plugin_update.ota_update()
    except Exception as e:
      decky_plugin.logger.error(e)

  async def reset_settings(self):
    try:
      with plugin_timeout.time_limit(15):
        return plugin_update.reset_settings()
    except Exception as e:
      decky_plugin.logger.error(e)

  async def supports_custom_ac_power_management(self):
    return ac_power.supports_custom_ac_power_management()

  async def get_ac_power_status(self):
    ac_power_path = ac_power.custom_ac_power_management_path()

    if ac_power_path and os.path.exists(ac_power_path):
      with open(ac_power_path, 'r') as file:
        current_status = file.read().strip()
        file.close()
        return current_status
    return None

  # Asyncio-compatible long-running code, executed in a task when the plugin is loaded
  async def _main(self):
    decky_plugin.logger.info("SimpleDeckyTDP Starting")
    try:
      mangohud_config_path = mangohud.initialize()
      decky_plugin.logger.info(f'MangoHud FPS config initialized at {mangohud_config_path}')
    except Exception as e:
      decky_plugin.logger.error(f'{__name__} failed to initialize MangoHud config: {e}')
    auto_tdp.start()
    if charge_limit.supports_charge_limit():
      charge_limit.initialize_charge_limit()

  # Function called first during the unload process, utilize this to handle your plugin being removed
  async def _unload(self):
    decky_plugin.logger.info("SimpleDeckyTDP Unloading")
    auto_tdp.shutdown()

  async def _uninstall(self):
    decky_plugin.logger.info("SimpleDeckyTDP Uninstalling")
    pass

