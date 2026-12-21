import subprocess
import os
import shutil
import decky_plugin
import device_utils
from plugin_settings import get_nested_setting

LOCAL_RYZENADJ = f'{decky_plugin.DECKY_USER_HOME}/.local/bin/ryzenadj'
NIX_RYZENADJ = f'{decky_plugin.DECKY_USER_HOME}/.nix-profile/bin/ryzenadj'
FALLBACK_RYZENADJ = f'{decky_plugin.DECKY_USER_HOME}/homebrew/plugins/SimpleDeckyTDP/bin/ryzenadj'

RYZENADJ_PATH = None

def get_ryzenadj_path():
  global RYZENADJ_PATH

  if RYZENADJ_PATH:
    return RYZENADJ_PATH

  if not device_utils.is_intel():
    # allow for custom override of ryzenadj for SteamOS
    if os.path.exists(LOCAL_RYZENADJ):
        RYZENADJ_PATH = LOCAL_RYZENADJ
    elif os.path.exists(NIX_RYZENADJ):
      RYZENADJ_PATH = NIX_RYZENADJ
    else:
      RYZENADJ_PATH = shutil.which('ryzenadj')

    if RYZENADJ_PATH == None and os.path.exists(FALLBACK_RYZENADJ):
      # last resort fallback
      RYZENADJ_PATH = FALLBACK_RYZENADJ

  return RYZENADJ_PATH

def set_tdp_limits_mw(spl_mw: int, sppt_mw: int, fppt_mw: int):
  """Apply separate STAPM/slow/fast limits using RyzenAdj's milliwatt units.

  The Lenovo firmware-attribute WMI interface accepts whole watts. RyzenAdj
  accepts milliwatts, allowing Auto TDP to make 100 mW control steps.
  """
  path = get_ryzenadj_path()
  if not path:
    return False

  try:
    commands = [
      path,
      "--stapm-limit", str(int(spl_mw)),
      "--slow-limit", str(int(sppt_mw)),
      "--fast-limit", str(int(fppt_mw)),
    ]
    completed = subprocess.run(
      commands,
      check=False,
      capture_output=True,
      text=True,
      timeout=4,
    )
    if completed.returncode != 0:
      decky_plugin.logger.error(
        f"RyzenAdj milliwatt TDP write failed ({completed.returncode}): "
        f"{completed.stderr.strip() or completed.stdout.strip()}"
      )
      return False
    return True
  except (OSError, subprocess.SubprocessError) as error:
    decky_plugin.logger.error(f"RyzenAdj milliwatt TDP write failed: {error}")
    return False


def set_tdp(tdp: int):
  tdp = tdp * 1000

  path = get_ryzenadj_path()

  if path:
    commands = [
      path,
      '--stapm-limit', f"{tdp}",
      '--fast-limit', f"{tdp}",
      '--slow-limit', f"{tdp}",
      '--tctl-temp', f"95",
      '--apu-skin-temp', f"95",
      '--dgpu-skin-temp', f"95"
    ]

    if get_advanced_option_value(
      # advanced_options.DefaultSettings.ENABLE_APU_SLOW_LIMIT.value
      'enableApuSlowLimit'
    ):
      commands.append('--apu-slow-limit')
      commands.append(f"{tdp}")


    decky_plugin.logger.info(f'setting TDP via ryzenadj with args {commands}')

    results = subprocess.call(commands)
    return results

def get_advanced_option_value(setting_name):
  # e.g. get_setting(LegionGoSettings.CUSTOM_TDP_MODE.value)
  return get_nested_setting(f'advanced.{setting_name}')
