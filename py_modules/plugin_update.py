import os
import stat
import decky_plugin
import subprocess
import urllib.request
import json
import ssl
import shutil

API_URL = "https://api.github.com/repos/aarron-lee/SimpleDeckyTDP/releases/latest"

def restart_decky_loader():
  env = os.environ.copy()
  env["LD_LIBRARY_PATH"] = ""
  cmd = f'echo "sudo systemctl restart plugin_loader.service" | sh'

  return subprocess.run(cmd, shell=True, check=True, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)

def recursive_chmod(path, perms):
  for dirpath, dirnames, filenames in os.walk(path):
    current_perms = os.stat(dirpath).st_mode
    os.chmod(dirpath, current_perms | perms)
    for filename in filenames:
      os.chmod(os.path.join(dirpath, filename), current_perms | perms)

def download_latest_build():
  # ssl._create_default_https_context = ssl._create_unverified_context
  gcontext = ssl.SSLContext()

  response = urllib.request.urlopen(API_URL, context=gcontext)
  json_data = json.load(response)

  download_url = json_data.get("assets")[0].get("browser_download_url")

  file_path = "/tmp/SimpleDeckyTDP.tar.gz"

  if download_url.endswith(".zip"):
    file_path = "/tmp/SimpleDeckyTDP.zip"

  with urllib.request.urlopen(download_url, context=gcontext) as response, open(file_path, 'wb') as output_file:
    output_file.write(response.read())
    output_file.close()

  return file_path

def ota_update():
  downloaded_filepath = download_latest_build()

  if os.path.exists(downloaded_filepath):
    plugin_dir = f'{decky_plugin.DECKY_USER_HOME}/homebrew/plugins/SimpleDeckyTDP'

    try:
      recursive_chmod(plugin_dir, stat.S_IWUSR)

      shutil.rmtree(plugin_dir)
    except Exception as e:
      decky_plugin.logger.error(f'ota error during removal of old plugin {e}')

    try:
      shutil.unpack_archive(downloaded_filepath, f"{decky_plugin.DECKY_USER_HOME}/homebrew/plugins")
      os.remove(downloaded_filepath)
    except Exception as e:
      decky_plugin.logger.error(f'error during install {e}')

    restart_decky_loader()

    return result

def get_latest_version():
  gcontext = ssl.SSLContext()

  response = urllib.request.urlopen(API_URL, context=gcontext)
  json_data = json.load(response)

  tag = json_data.get("tag_name")
  # if tag is a v* tag, remove the v
  if tag.startswith("v"):
      tag = tag[1:]
  return tag

def reset_settings():
  """Remove plugin-owned configuration and restore managed runtime controls."""
  warnings = []

  # Stop Auto TDP before touching its generated config or logs. This also
  # restores the active profile SPL and removes its live mangoapp log block.
  try:
    import auto_tdp
    auto_tdp.shutdown()
  except Exception as error:
    warnings.append(f"Auto TDP shutdown: {error}")
    decky_plugin.logger.warning(
      f"Could not stop Auto TDP cleanly during reset: {error}"
    )

  # Return a user-selected sched-ext scheduler to scx_loader's configured
  # system default before deleting the plugin's AC/DC scheduler preferences.
  try:
    import sched_ext
    sched_ext.apply_profile({"scheduler": "system", "mode": 0})
  except Exception as error:
    warnings.append(f"sched-ext reset: {error}")
    decky_plugin.logger.warning(
      f"Could not restore the system sched-ext default during reset: {error}"
    )

  # Charge limit is applied to device firmware, so deleting settings.json alone
  # would otherwise leave a user-selected limit active after reset.
  try:
    import charge_limit
    if charge_limit.supports_charge_limit():
      from devices import rog_ally
      if not rog_ally.set_charge_limit(100):
        warnings.append("Charge limit reset was not confirmed")
  except Exception as error:
    warnings.append(f"charge limit reset: {error}")
    decky_plugin.logger.warning(
      f"Could not restore the default charge limit during reset: {error}"
    )

  # Remove only SimpleDeckyTDP's MangoHud directives, telemetry block and
  # generated logs. Unrelated user MangoHud configuration is preserved.
  try:
    import mangohud
    if not mangohud.reset_plugin_configuration():
      warnings.append("Some MangoHud or Auto TDP files could not be removed")
  except Exception as error:
    warnings.append(f"MangoHud reset: {error}")
    decky_plugin.logger.warning(
      f"Could not clear SimpleDeckyTDP MangoHud files: {error}"
    )

  settings_directory = (
    os.environ.get("DECKY_PLUGIN_SETTINGS_DIR")
    or os.path.join(
      decky_plugin.DECKY_USER_HOME,
      "homebrew",
      "settings",
      "SimpleDeckyTDP",
    )
  )
  try:
    if os.path.isdir(settings_directory):
      shutil.rmtree(settings_directory)
    elif os.path.isfile(os.path.join(settings_directory, "settings.json")):
      os.remove(os.path.join(settings_directory, "settings.json"))
    decky_plugin.logger.info(
      f"Removed SimpleDeckyTDP settings directory: {settings_directory}"
    )
  except Exception as error:
    decky_plugin.logger.error(
      f"Could not remove SimpleDeckyTDP settings directory {settings_directory}: {error}"
    )
    return {"success": False, "error": str(error), "warnings": warnings}

  try:
    restart_result = restart_decky_loader()
  except Exception as error:
    decky_plugin.logger.error(f"Could not restart Decky after settings reset: {error}")
    return {"success": False, "error": str(error), "warnings": warnings}

  return {"success": True, "warnings": warnings, "restart": str(restart_result)}
