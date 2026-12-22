"""MangoHud-backed Auto TDP controller.

Decky profile data is authoritative. MangoHud is used only as a telemetry
source; power limits are always derived from the active Decky profile.
"""

import csv
import math
import os
import socket
import threading
import time
from collections import deque
from pathlib import Path

import decky_plugin
import advanced_options
import cpu_utils
import device_utils
import mangohud
import ryzenadj
from devices import lenovo
from plugin_settings import get_saved_settings


CONTROL_INTERVAL_SECONDS = 1.01
# Match Handheld Companion's fast watchdog value. Its source comment says
# "100ms", but the actual configured timer interval is 115 milliseconds.
MANGOAPP_LOG_INTERVAL_MS = 115
FAST_CONTROL_INTERVAL_SECONDS = MANGOAPP_LOG_INTERVAL_MS / 1000.0
TELEMETRY_POLL_SECONDS = FAST_CONTROL_INTERVAL_SECONDS
TELEMETRY_STALE_SECONDS = 5.0
LOG_START_TIMEOUT_SECONDS = 20.0
TELEMETRY_RECOVERY_RETRY_SECONDS = 5.0
# These are discovery checks only. CSV ingestion remains at 115 ms; discovery
# is slower to avoid repeatedly scanning /proc and the log directory.
MANGOAPP_CONFIG_REFRESH_SECONDS = 2.0
LOG_DISCOVERY_REFRESH_SECONDS = 2.0
MIN_TDP_WRITE_INTERVAL_SECONDS = 1.01
HISTORY_SIZE = 6
RYZENADJ_TDP_INCREMENT_W = 0.1


class MangoHudSample:
  def __init__(self, fps):
    self.fps = float(fps)


class MangoHudCsvTail:
  """Incrementally parse classic MangoHud CSV output."""

  def __init__(self):
    self.path = None
    self.offset = 0
    self.pending = ""
    self.fps_index = None
    self.identity = None

  def reset(self):
    self.offset = 0
    self.pending = ""
    self.fps_index = None

  def read_new(self, path):
    path = Path(path)
    if self.path != path:
      self.path = path
      self.reset()

    try:
      stat = path.stat()
      identity = (stat.st_dev, stat.st_ino)
      if identity != self.identity or stat.st_size < self.offset:
        self.reset()
        self.identity = identity

      with path.open("rb") as stream:
        stream.seek(self.offset)
        chunk = stream.read()
        self.offset = stream.tell()
    except (OSError, FileNotFoundError):
      return []

    if not chunk:
      return []

    self.pending += chunk.decode("utf-8", errors="replace")
    lines = self.pending.splitlines(keepends=True)
    self.pending = ""
    if lines and not lines[-1].endswith(("\n", "\r")):
      self.pending = lines.pop()

    samples = []
    for line in lines:
      try:
        row = next(csv.reader([line]))
      except (csv.Error, StopIteration):
        continue

      normalized = [cell.strip().lower() for cell in row]
      if self.fps_index is None:
        if "fps" in normalized:
          self.fps_index = normalized.index("fps")
        continue

      if len(row) <= self.fps_index:
        continue

      try:
        fps = float(row[self.fps_index])
      except (TypeError, ValueError):
        continue

      if not math.isfinite(fps) or fps <= 0:
        continue

      # MangoHud also writes frametime to its CSV, but Auto TDP intentionally
      # consumes only FPS. Frametime is neither parsed nor retained here.
      samples.append(MangoHudSample(fps))

    return samples


class HandheldCompanionStyleController:
  """Port of HC's FPS-error/dipper/damper Auto TDP controller."""

  def __init__(self, minimum_spl, maximum_spl, target_fps, spl_increment=1):
    if minimum_spl <= 0 or maximum_spl < minimum_spl:
      raise ValueError("Invalid Auto TDP SPL range")
    if target_fps < 5 or target_fps > 144:
      raise ValueError("Auto TDP target FPS must be between 5 and 144")
    if not math.isfinite(float(spl_increment)) or float(spl_increment) <= 0:
      raise ValueError("Auto TDP SPL increment must be positive")

    self.minimum_spl = float(minimum_spl)
    self.maximum_spl = float(maximum_spl)
    self.target_fps = float(target_fps)
    self.spl_increment = float(spl_increment)
    self.spl = self._quantize(self.maximum_spl)
    self.first_sample = True
    self.history = deque([0.0] * HISTORY_SIZE, maxlen=HISTORY_SIZE)
    self.setpoint_met_counter = 0
    self.small_dip_counter = 0
    self.previous_fps = None

  def _quantize(self, value):
    """Round to the active backend's supported watt increment."""
    value = min(self.maximum_spl, max(self.minimum_spl, float(value)))
    steps = round((value - self.minimum_spl) / self.spl_increment)
    quantized = self.minimum_spl + steps * self.spl_increment
    maximum_steps = math.floor(
      (self.maximum_spl - self.minimum_spl) / self.spl_increment + 1e-9
    )
    quantized = min(
      self.minimum_spl + maximum_steps * self.spl_increment,
      max(self.minimum_spl, quantized),
    )
    return round(quantized, 3)

  def _average_history(self, count):
    values = list(self.history)[:count]
    return sum(values) / count

  def _dipper(self, actual_fps):
    self.history.appendleft(actual_fps)
    modifier = 0.0

    if self.target_fps - 1 <= actual_fps <= self.target_fps + 1:
      self.setpoint_met_counter += 1
      average_three = self._average_history(3)
      if (
        self.setpoint_met_counter >= 3
        and self.setpoint_met_counter < 6
        and self.target_fps - 0.5 <= average_three <= self.target_fps + 0.1
      ):
        self.small_dip_counter += 1
        modifier = self.target_fps + 0.5 - actual_fps
      else:
        average_all = self._average_history(HISTORY_SIZE)
        if (
          self.small_dip_counter >= 3
          and self.target_fps - 0.5 <= average_all <= self.target_fps + 0.1
        ):
          modifier = self.target_fps + 1.5 - actual_fps
          self.setpoint_met_counter = 6
    else:
      self.setpoint_met_counter = 0
      self.small_dip_counter = 0

    return modifier

  def update(self, actual_fps):
    if not math.isfinite(actual_fps):
      return self.spl

    # Match Handheld Companion's guard against extreme telemetry values.
    actual_fps = min(500.0, max(5.0, actual_fps))
    dipper = self._dipper(actual_fps)
    error = self.target_fps - actual_fps - dipper
    lower_limit = -100.0 if actual_fps >= 2.5 * self.target_fps else -5.0
    error = min(15.0, max(lower_limit, error))

    adjustment = error * self.spl / actual_fps * 0.9
    if self.previous_fps is None:
      damper = 0.0
      self.previous_fps = actual_fps
    else:
      derivative = actual_fps - self.previous_fps
      derivative /= CONTROL_INTERVAL_SECONDS
      damper = self.spl / actual_fps * -0.1 * derivative
      self.previous_fps = actual_fps

    # Keep HC's full proportional + derivative correction. Retain the precise
    # controller value internally; only quantize when preparing a hardware write.
    total_adjustment = adjustment + damper

    if not self.first_sample:
      self.spl += total_adjustment
    else:
      self.first_sample = False

    self.spl = min(self.maximum_spl, max(self.minimum_spl, self.spl))
    return self.spl


def profile_power_limits(spl, sppt_offset, fppt_offset):
  """Preserve profile-relative boost offsets in whole-watt Lenovo WMI units."""
  spl = max(1, int(round(float(spl))))
  sppt = max(spl, spl + max(0, int(sppt_offset)))
  fppt = max(sppt, spl + max(0, int(fppt_offset)))
  return spl, sppt, fppt


def profile_power_limits_mw(spl, sppt_offset, fppt_offset, firmware_ranges):
  """Return SPL/SPPT/FPPT in mW, clamped to Lenovo's per-attribute WMI ranges."""
  ranges = {}
  for key in ("spl", "sppt", "fppt"):
    bounds = firmware_ranges.get(key)
    if not bounds or bounds[0] is None or bounds[1] is None:
      raise RuntimeError(f"Lenovo {key.upper()} firmware range is unavailable")
    ranges[key] = (int(bounds[0]) * 1000, int(bounds[1]) * 1000)

  raw_spl = int(round(float(spl) * 1000))
  raw_sppt = raw_spl + max(0, int(sppt_offset)) * 1000
  raw_fppt = raw_spl + max(0, int(fppt_offset)) * 1000

  # Preserve SPL <= SPPT <= FPPT while respecting each Lenovo firmware ceiling.
  spl_min = ranges["spl"][0]
  spl_max = min(ranges["spl"][1], ranges["sppt"][1], ranges["fppt"][1])
  if spl_min > spl_max:
    raise RuntimeError("Lenovo firmware exposes an incompatible SPL range")
  spl_mw = min(spl_max, max(spl_min, raw_spl))

  sppt_min = max(ranges["sppt"][0], spl_mw)
  sppt_max = min(ranges["sppt"][1], ranges["fppt"][1])
  if sppt_min > sppt_max:
    raise RuntimeError("Lenovo firmware exposes an incompatible SPPT range")
  sppt_mw = min(sppt_max, max(sppt_min, raw_sppt))

  fppt_min = max(ranges["fppt"][0], sppt_mw)
  fppt_max = ranges["fppt"][1]
  if fppt_min > fppt_max:
    raise RuntimeError("Lenovo firmware exposes an incompatible FPPT range")
  fppt_mw = min(fppt_max, max(fppt_min, raw_fppt))
  return spl_mw, sppt_mw, fppt_mw


class AutoTdpControllerService:
  def __init__(self):
    self.lock = threading.RLock()
    self.shutdown_event = threading.Event()
    self.thread = None
    self.enabled = False
    self.owns_profile = False
    self.signature = None
    self.profile_id = None
    self.profile = None
    self.controller = None
    self.minimum_spl = None
    self.maximum_spl = None
    self.spl_increment = 1.0
    self.firmware_spl_increment = 1.0
    self.firmware_ranges = {}
    self.write_backend = "lenovo_wmi"
    self.sppt_offset = 0
    self.fppt_offset = 0
    self.target_fps = 60
    self.csv_tail = MangoHudCsvTail()
    self.log_path = None
    self.logging_started_at = None
    self.logging_started_monotonic = None
    self.last_sample_at = None
    self.last_control_at = 0.0
    # Match HC's adaptive watchdog: poll at the MangoHud CSV cadence when the
    # setpoint is stable; return to the 1.01 s write cadence after a change.
    self.control_interval_seconds = CONTROL_INTERVAL_SECONDS
    self.last_write_at = 0.0
    self.last_applied_spl = None
    self.pending_samples = []
    self.pending_spl = None
    self.enabled_sockets = set()
    self.mangoapp_config_path = None
    self.next_mangoapp_config_check_at = 0.0
    self.next_log_discovery_check_at = 0.0
    self.failure_count = 0
    self.pending_restore = None
    self.logging_restart_attempted = False
    self.session_started_monotonic = None
    self.no_socket_warned = False
    self.telemetry_failure_reason = None
    self.telemetry_recovery_retry_at = None

  def start(self):
    """Start the worker only while Auto TDP owns an active/recovering profile."""
    while True:
      with self.lock:
        should_run = self.enabled or (
          self.owns_profile and self.telemetry_failure_reason is not None
        )
        if not should_run:
          return

        thread = self.thread
        if thread is None or not thread.is_alive():
          self.shutdown_event.clear()
          self.thread = threading.Thread(
            target=self._run,
            name="SimpleDeckyTDP-AutoTDP",
            daemon=True,
          )
          self.thread.start()
          return

        if not self.shutdown_event.is_set():
          return

      # A previous deactivation requested shutdown. Join outside the service
      # lock before clearing the event or creating the next worker.
      if thread is threading.current_thread():
        return
      thread.join()
      with self.lock:
        if self.thread is thread and not thread.is_alive():
          self.thread = None

  def _stop_worker(self, only_if_inactive=False):
    """Wake and join the worker without holding the lock it needs to exit."""
    with self.lock:
      should_run = self.enabled or (
        self.owns_profile and self.telemetry_failure_reason is not None
      )
      if only_if_inactive and should_run:
        return

      self.shutdown_event.set()
      thread = self.thread

    if (
      thread
      and thread.is_alive()
      and thread is not threading.current_thread()
    ):
      thread.join(timeout=2)

    with self.lock:
      if self.thread is thread and thread and not thread.is_alive():
        self.thread = None

  def stop_worker_if_inactive(self):
    """Stop a worker left over after an unsuccessful profile activation."""
    self._stop_worker(only_if_inactive=True)

  def _profile_values(self, profile):
    try:
      spl = int(profile.get("tdp", 0))
      sppt_offset = max(0, int(profile.get("spptOffset", 0)))
      fppt_offset = max(sppt_offset, int(profile.get("fpptOffset", 0)))
      target_fps = int(profile.get("autoTdpTargetFps", 60))
    except (TypeError, ValueError):
      raise ValueError("Auto TDP profile contains invalid values")

    if spl <= 0:
      raise ValueError("Auto TDP requires a valid profile SPL")
    if not 5 <= target_fps <= 144:
      raise ValueError("Auto TDP target FPS must be between 5 and 144")

    return spl, sppt_offset, fppt_offset, target_fps

  def _supported_minimum(self):
    if not device_utils.is_legion_go_2():
      raise RuntimeError("Auto TDP currently requires a Lenovo Legion Go 2")
    if not advanced_options.tdp_control_enabled():
      raise RuntimeError("TDP control is disabled")
    if not lenovo.supports_wmi_tdp():
      raise RuntimeError("Lenovo WMI TDP controls are unavailable")

    firmware_min, firmware_max = lenovo.get_tdp_limit(lenovo.STAPM_SUFFIX)
    if firmware_min is None or firmware_max is None:
      raise RuntimeError("Lenovo firmware SPL range is unavailable")

    saved_settings = get_saved_settings()
    settings_min = saved_settings.get("minTdp")
    settings_max = saved_settings.get("maxTdp")
    minimum = max(
      int(firmware_min),
      int(settings_min) if isinstance(settings_min, (int, float)) and not isinstance(settings_min, bool) else int(firmware_min),
    )
    maximum = min(
      int(firmware_max),
      int(settings_max) if isinstance(settings_max, (int, float)) and not isinstance(settings_max, bool) else int(firmware_max),
    )
    spl_increment = lenovo.get_tdp_increment(lenovo.STAPM_SUFFIX)
    ranges = {
      "spl": lenovo.get_tdp_limit(lenovo.STAPM_SUFFIX),
      "sppt": lenovo.get_tdp_limit(lenovo.SLOW_SUFFIX),
      "fppt": lenovo.get_tdp_limit(lenovo.FAST_SUFFIX),
    }
    return minimum, maximum, max(1, int(spl_increment or 1)), ranges

  def configure(self, profile, profile_id="default", retry_after_failure=False):
    profile = profile or {}
    try:
      spl, sppt_offset, fppt_offset, target_fps = self._profile_values(profile)
    except ValueError as error:
      decky_plugin.logger.error(f"Auto TDP configuration rejected: {error}")
      return False

    enabled = bool(profile.get("autoTdpEnabled", False))
    saved_settings = get_saved_settings()
    configured_min = saved_settings.get("minTdp")
    configured_max = saved_settings.get("maxTdp")
    configured_min = (
      int(configured_min)
      if isinstance(configured_min, (int, float)) and not isinstance(configured_min, bool)
      else None
    )
    configured_max = (
      int(configured_max)
      if isinstance(configured_max, (int, float)) and not isinstance(configured_max, bool)
      else None
    )
    signature = (
      str(profile_id),
      enabled,
      spl,
      sppt_offset,
      fppt_offset,
      target_fps,
      configured_min,
      configured_max,
    )

    with self.lock:
      if signature == self.signature:
        # A telemetry failure leaves the service owning the profile but no
        # longer adapting. A subsequent profile-application event (for
        # example, launching another game while per-game profiles are off)
        # should retry telemetry rather than treating the old ownership as
        # proof that the controller is still running.
        retry_after_telemetry_failure = (
          enabled
          and self.owns_profile
          and not self.enabled
          and self.telemetry_failure_reason is not None
        )
        if not retry_after_telemetry_failure or not retry_after_failure:
          return self.owns_profile
        decky_plugin.logger.info(
          f"Auto TDP retrying profile {profile_id} after telemetry fallback"
        )

      was_owned = self.owns_profile
      if self.enabled or was_owned:
        self._stop_logging_locked()

      # Do not let a profile transition cause a second Lenovo WMI write inside
      # the 1.01-second minimum interval after the previous Auto TDP write.
      self._wait_for_write_cooldown_locked()

      self.signature = signature
      self.profile_id = str(profile_id)
      self.profile = {
        "tdp": spl,
        "spptOffset": sppt_offset,
        "fpptOffset": fppt_offset,
        "autoTdpEnabled": enabled,
        "autoTdpTargetFps": target_fps,
      }
      self.controller = None
      self.enabled = False
      self.owns_profile = False
      self.pending_samples = []
      self.pending_spl = None
      self.csv_tail = MangoHudCsvTail()
      self.log_path = None
      self.logging_started_at = None
      self.logging_started_monotonic = None
      self.last_sample_at = None
      self.last_control_at = time.monotonic()
      self.enabled_sockets.clear()
      self.mangoapp_config_path = None
      self.next_mangoapp_config_check_at = 0.0
      self.next_log_discovery_check_at = 0.0
      self.failure_count = 0
      self.pending_restore = None
      self.logging_restart_attempted = False
      self.session_started_monotonic = time.monotonic() if enabled else None
      self.no_socket_warned = False
      self.telemetry_failure_reason = None
      self.telemetry_recovery_retry_at = None
      self.last_applied_spl = None
      self.control_interval_seconds = CONTROL_INTERVAL_SECONDS

      if not enabled:
        return False

      try:
        minimum_spl, firmware_maximum, firmware_increment, firmware_ranges = (
          self._supported_minimum()
        )
        maximum_spl = min(spl, firmware_maximum)
        if minimum_spl > maximum_spl:
          raise RuntimeError(
            f"Profile SPL {maximum_spl} W is below the safe firmware minimum "
            f"of {minimum_spl} W"
          )

        # WMI establishes the profile's hard ceiling. Where RyzenAdj is present,
        # its milliwatt interface provides 0.1 W adaptive steps underneath that
        # ceiling. Otherwise we stay entirely on the firmware's advertised step.
        ryzenadj_path = ryzenadj.get_ryzenadj_path()
        can_use_ryzenadj = bool(ryzenadj_path) and all(
          bounds and bounds[0] is not None and bounds[1] is not None
          for bounds in firmware_ranges.values()
        )
        self.write_backend = "ryzenadj_mw" if can_use_ryzenadj else "lenovo_wmi"
        self.firmware_ranges = firmware_ranges
        self.firmware_spl_increment = float(firmware_increment)
        self.spl_increment = (
          RYZENADJ_TDP_INCREMENT_W if can_use_ryzenadj
          else float(firmware_increment)
        )
        self.minimum_spl = float(minimum_spl)
        self.maximum_spl = float(maximum_spl)
        self.sppt_offset = sppt_offset
        self.fppt_offset = fppt_offset
        self.target_fps = target_fps
        self.controller = HandheldCompanionStyleController(
          self.minimum_spl,
          self.maximum_spl,
          target_fps,
          spl_increment=self.spl_increment,
        )

        # First put the firmware attributes at this profile's maximum. On the
        # RyzenAdj path this remains the firmware ceiling while the SMU receives
        # the finer-grained live limits after the EC-safe cooldown.
        wmi_limits = profile_power_limits(
          maximum_spl, sppt_offset, fppt_offset
        )
        self.last_write_at = time.monotonic()
        result = cpu_utils.set_tdp(*wmi_limits)
        self.last_write_at = time.monotonic()
        if result is not True:
          raise RuntimeError(
            f"Could not apply the profile's WMI ceiling (result={result!r})"
          )

        readback = lenovo.read_current_tdp_values()
        actual_spl = readback.get("spl")
        if actual_spl is None:
          raise RuntimeError("Lenovo WMI did not return the applied SPL")
        actual_spl = float(actual_spl)
        if actual_spl < self.minimum_spl:
          raise RuntimeError(
            f"Firmware applied {actual_spl:g} W SPL, below the configured "
            f"minimum of {self.minimum_spl:g} W"
          )

        # The WMI interface may clamp limits to per-attribute ceilings.
        # Anchor the controller to the SPL it actually applied.
        self.maximum_spl = min(self.maximum_spl, actual_spl)
        self.controller.maximum_spl = self.maximum_spl
        self.controller.spl = actual_spl

        if self.write_backend == "ryzenadj_mw":
          # Do not let a stale WMI/SMU update race the first high-resolution
          # write. The worker will apply this max setpoint after 1.01 seconds.
          self.last_applied_spl = None
          self.pending_spl = self.controller._quantize(self.controller.spl)
        else:
          self.last_applied_spl = actual_spl

        self.enabled = True
        self.owns_profile = True
        decky_plugin.logger.info(
          f"Auto TDP enabled for profile {self.profile_id}: "
          f"{self.minimum_spl:g}-{self.maximum_spl:g} W at {target_fps} FPS; "
          f"backend={self.write_backend}, step={self.spl_increment:g} W"
        )
        return True
      except Exception as error:
        self.enabled = False
        self.owns_profile = False
        self.controller = None
        self.profile = None
        self.pending_spl = None
        self._wait_for_write_cooldown_locked()
        self.signature = None
        self.session_started_monotonic = None
        decky_plugin.logger.error(f"Auto TDP could not be enabled: {error}")
        return False

  def _stop_logging_locked(self):
    try:
      # Gamescope's mangoapp uses autostart_log rather than the per-game
      # MangoHud control socket. Remove our block when Auto TDP stops.
      mangohud.disable_mangoapp_logging(self.mangoapp_config_path)
    except Exception as error:
      decky_plugin.logger.warning(f"Auto TDP could not disable mangoapp logging: {error}")
    if self.log_path:
      try:
        # Protect the current CSV while pruning older closed logs.
        mangohud.cleanup_logs(active_path=self.log_path)
      except Exception as error:
        decky_plugin.logger.warning(f"Auto TDP could not prune MangoHud logs: {error}")
    self.enabled_sockets.clear()
    self.mangoapp_config_path = None
    self.next_mangoapp_config_check_at = 0.0
    self.next_log_discovery_check_at = 0.0

  def _wait_for_write_cooldown_locked(self):
    """Wait until at least 1.01 seconds have elapsed after the last WMI sequence."""
    while self.last_write_at:
      remaining = MIN_TDP_WRITE_INTERVAL_SECONDS - (
        time.monotonic() - self.last_write_at
      )
      if remaining <= 0:
        return
      time.sleep(remaining)

  def _write_spl_now_locked(self, spl):
    self.pending_spl = None
    self.last_write_at = time.monotonic()
    try:
      if self.write_backend == "ryzenadj_mw":
        limits_mw = profile_power_limits_mw(
          spl,
          self.sppt_offset,
          self.fppt_offset,
          self.firmware_ranges,
        )
        result = ryzenadj.set_tdp_limits_mw(*limits_mw)
        if result is not True:
          # Keep Auto TDP functional if RyzenAdj exists but cannot control this
          # firmware/kernel. Switch to Lenovo's verified whole-watt interface.
          self.write_backend = "lenovo_wmi"
          self.spl_increment = self.firmware_spl_increment
          self.controller.spl_increment = self.firmware_spl_increment
          self.pending_spl = self.controller._quantize(spl)
          self.last_applied_spl = None
          self.failure_count = 0
          decky_plugin.logger.warning(
            "Auto TDP RyzenAdj write failed; switching to Lenovo WMI "
            f"({self.firmware_spl_increment:g} W firmware steps)"
          )
          return None

        self.last_applied_spl = round(limits_mw[0] / 1000.0, 3)
        self.failure_count = 0
        decky_plugin.logger.info(
          f"Auto TDP applied RyzenAdj SPL/SPPT/FPPT "
          f"{limits_mw[0]}/{limits_mw[1]}/{limits_mw[2]} mW"
        )
        return True

      limits = profile_power_limits(spl, self.sppt_offset, self.fppt_offset)
      # Legion Go 2's WMI path returns an explicit bool. None must never be
      # treated as success (for example, when TDP control was disabled).
      result = cpu_utils.set_tdp(*limits)
      if result is not True:
        raise RuntimeError(
          f"Lenovo WMI did not confirm the requested limits (result={result!r})"
        )
      readback = lenovo.read_current_tdp_values()
      actual_spl = readback.get("spl")
      if actual_spl is None:
        raise RuntimeError("Lenovo WMI did not return the applied SPL")
      self.last_applied_spl = float(actual_spl)
      actual_sppt = readback.get("sppt")
      actual_fppt = readback.get("fppt")
      self.failure_count = 0
      decky_plugin.logger.info(
        f"Auto TDP applied WMI SPL/SPPT/FPPT "
        f"{self.last_applied_spl:g}/"
        f"{actual_sppt if actual_sppt is not None else limits[1]}/"
        f"{actual_fppt if actual_fppt is not None else limits[2]} W"
      )
      return True
    except Exception as error:
      self.failure_count += 1
      decky_plugin.logger.error(
        f"Auto TDP TDP write failed ({self.failure_count}/3): {error}"
      )
      return False
    finally:
      # Enforce the minimum interval after the complete WMI/SMU write sequence.
      self.last_write_at = time.monotonic()

  def _apply_spl_locked(self, spl, force=False):
    target = (
      self.controller._quantize(spl)
      if self.controller is not None else float(spl)
    )
    if self.write_backend == "ryzenadj_mw":
      if (
        not force
        and self.last_applied_spl is not None
        and abs(float(self.last_applied_spl) - target) < self.spl_increment / 2
      ):
        self.pending_spl = None
        return True
    else:
      limits = profile_power_limits(target, self.sppt_offset, self.fppt_offset)
      if not force and self.last_applied_spl == limits[0]:
        self.pending_spl = None
        return True
      target = limits[0]

    self.pending_spl = target
    remaining = MIN_TDP_WRITE_INTERVAL_SECONDS - (
      time.monotonic() - self.last_write_at
    )
    if self.last_write_at and remaining > 0:
      # Keep only the newest target until the EC-safe interval expires.
      return None

    return self._write_spl_now_locked(target)

  def _flush_pending_write_locked(self):
    if not self.enabled or self.pending_spl is None:
      return

    remaining = MIN_TDP_WRITE_INTERVAL_SECONDS - (
      time.monotonic() - self.last_write_at
    )
    if self.last_write_at and remaining > 0:
      return

    result = self._write_spl_now_locked(self.pending_spl)
    if result is False and self.failure_count >= 3:
      decky_plugin.logger.error(
        "Auto TDP stopped after three consecutive Lenovo WMI write failures"
      )
      self._restore_profile_after_failure_locked(
        "Three consecutive Lenovo WMI write failures"
      )

  def _restore_profile_locked(self):
    if not self.profile:
      return
    try:
      # Restore the effective profile ceiling, not the raw saved profile TDP.
      # The controller may already have been cleared after telemetry fallback;
      # RyzenAdj writes bypass cpu_utils' global-range clamp.
      restore_spl = (
        self.maximum_spl
        if self.maximum_spl is not None
        else float(self.profile["tdp"])
      )
      result = self._apply_spl_locked(restore_spl, force=True)
      if result is True:
        return

      if self.write_backend == "lenovo_wmi":
        # RyzenAdj can be present but fail on a particular firmware/driver.
        # If its fallback was selected during restore, explicitly write the
        # effective profile ceiling through Lenovo WMI instead of leaving a
        # queued write behind after the controller has stopped.
        self._wait_for_write_cooldown_locked()
        result = self._write_spl_now_locked(restore_spl)
        if result is not True:
          raise RuntimeError("Lenovo WMI did not confirm profile SPL restore")
    except Exception as error:
      decky_plugin.logger.error(f"Auto TDP failed to restore profile limits: {error}")

  def stop(self, restore=True):
    with self.lock:
      was_owned = self.owns_profile
      self.enabled = False
      self._stop_logging_locked()
      self._wait_for_write_cooldown_locked()
      if restore and was_owned:
        self._restore_profile_locked()
      self.owns_profile = False
      self.controller = None
      self.pending_samples = []
      self.pending_spl = None
      self.log_path = None
      self.logging_started_at = None
      self.logging_started_monotonic = None
      self.session_started_monotonic = None
      self.last_sample_at = None
      self.signature = None
      self.profile = None
      self.telemetry_failure_reason = None
      self.telemetry_recovery_retry_at = None

  def deactivate_for_manual_write(self):
    """Stop Auto TDP and its worker before applying a manual profile write."""
    with self.lock:
      if self.owns_profile or self.enabled or self.profile is not None:
        self.stop(restore=False)
      else:
        self._wait_for_write_cooldown_locked()

    # The worker may be waiting on its 115 ms telemetry cadence. Signal it and
    # join after releasing the service lock so it can observe shutdown cleanly.
    self._stop_worker()

  def shutdown(self):
    self.shutdown_event.set()
    self.stop(restore=True)
    thread = self.thread
    if thread and thread.is_alive() and thread is not threading.current_thread():
      thread.join(timeout=2)
    self.thread = None

  def _discover_logging_locked(self, now):
    # Steam Game Mode runs MangoHud through Gamescope's mangoapp. Steam passes
    # mangoapp a generated MANGOHUD_CONFIGFILE (usually under /tmp), so writing
    # the user's global MangoHud.conf does not reliably configure this logger.
    # Re-check periodically because Steam rewrites the temporary file when
    # the performance overlay level changes.
    if now >= self.next_mangoapp_config_check_at:
      self.next_mangoapp_config_check_at = (
        now + MANGOAPP_CONFIG_REFRESH_SECONDS
      )
      config_path = mangohud.enable_mangoapp_logging(
        mangohud.get_log_directory(),
        MANGOAPP_LOG_INTERVAL_MS,
      )
      if config_path and config_path != self.mangoapp_config_path:
        self.mangoapp_config_path = config_path
        self.logging_started_at = time.time()
        self.logging_started_monotonic = now
        self.no_socket_warned = False
        decky_plugin.logger.info(
          "Auto TDP enabled telemetry through Gamescope mangoapp: "
          f"{config_path}"
        )

    if self.logging_started_at is None:
      return

    # Log-file discovery is separate from telemetry ingestion. Keep it below
    # the 5-second stale-data threshold so rotation is detected before the
    # controller mistakes a rotated file for lost telemetry.
    if now < self.next_log_discovery_check_at:
      return
    self.next_log_discovery_check_at = now + LOG_DISCOVERY_REFRESH_SECONDS

    latest_log = mangohud.find_latest_log(self.logging_started_at - 2.0)
    if latest_log and latest_log != self.log_path:
      self.log_path = latest_log
      # Initialize the CSV header/offset but discard existing rows, so no
      # pre-session FPS data can be mistaken for live telemetry. The tail
      # keeps its offset if the same file is rediscovered after fallback.
      self.csv_tail.read_new(latest_log)
      try:
        mangohud.cleanup_logs(active_path=latest_log)
      except Exception as error:
        decky_plugin.logger.warning(f"Auto TDP could not prune MangoHud logs: {error}")
      decky_plugin.logger.info(f"Auto TDP reading mangoapp CSV log: {latest_log}")

  def _read_samples_locked(self, now):
    if not self.log_path:
      return

    samples = self.csv_tail.read_new(self.log_path)
    if samples:
      self.pending_samples.extend(samples)
      self.last_sample_at = now
      # Allow another one-shot recovery after each successful logging period.
      # This also handles MangoHud's configured six-hour log_duration rotation.
      self.logging_restart_attempted = False

  def _process_samples_locked(self, now):
    if not self.pending_samples:
      return
    if now - self.last_control_at < self.control_interval_seconds:
      return

    samples = self.pending_samples
    self.pending_samples = []
    self.last_control_at = now

    fps_values = [sample.fps for sample in samples if sample.fps > 0]
    if not fps_values:
      return

    # HC uses the current FPS reading rather than averaging an entire batch.
    # When the quantized setpoint is unchanged, check again at the live
    # mangoapp sampling cadence. After a setpoint change, use HC's 1.01 s
    # interval, which also leaves time for the previous limit write to settle.
    actual_fps = fps_values[-1]
    previous_spl = self.controller.spl
    desired_spl = self.controller.update(actual_fps)
    # HC switches back to its 1.01 s cadence whenever its precise internal
    # AutoTDP value changes, even when hardware quantization hides that change.
    setpoint_changed = desired_spl != previous_spl
    self.control_interval_seconds = (
      CONTROL_INTERVAL_SECONDS
      if setpoint_changed else FAST_CONTROL_INTERVAL_SECONDS
    )
    self._apply_spl_locked(desired_spl)
    if self.failure_count >= 3:
      decky_plugin.logger.error("Auto TDP stopped after three consecutive Lenovo WMI write failures")
      self._restore_profile_after_failure_locked(
        "Three consecutive Lenovo WMI write failures"
      )

  def _handle_telemetry_health_locked(self, now):
    if self.logging_started_monotonic is None:
      # No Gamescope mangoapp config means Steam Game Mode telemetry is not
      # available yet. Keep the profile SPL and continue looking for mangoapp.
      if (
        self.session_started_monotonic is not None
        and now - self.session_started_monotonic > LOG_START_TIMEOUT_SECONDS
        and not self.no_socket_warned
      ):
        decky_plugin.logger.warning(
          "Auto TDP is waiting for the Gamescope mangoapp config; "
          "holding the profile SPL until telemetry becomes available"
        )
        self.no_socket_warned = True
      return

    if self.last_sample_at is None:
      if now - self.logging_started_monotonic > LOG_START_TIMEOUT_SECONDS:
        decky_plugin.logger.warning(
          "Auto TDP did not receive Gamescope mangoapp CSV samples; "
          "falling back to the profile SPL"
        )
        self._restore_profile_after_failure_locked(
          "Gamescope mangoapp logging started but no CSV telemetry arrived"
        )
      return

    if now - self.last_sample_at > TELEMETRY_STALE_SECONDS:
      decky_plugin.logger.warning(
        "Auto TDP Gamescope mangoapp telemetry became stale; falling back to the profile SPL"
      )
      self._restore_profile_after_failure_locked(
        "Gamescope mangoapp telemetry became stale"
      )

  def _restore_profile_after_failure_locked(self, reason):
    # Keep the effective profile ceiling in place while telemetry recovers.
    # Ownership remains with Auto TDP so ordinary profile polling cannot
    # overwrite the safe fallback or restart the controller on every poll.
    self.enabled = False
    self.telemetry_failure_reason = reason
    self._stop_logging_locked()
    self._wait_for_write_cooldown_locked()
    self.pending_spl = None
    self._restore_profile_locked()
    self.controller = None
    self.pending_samples = []
    self.logging_started_at = None
    self.logging_started_monotonic = None
    self.last_sample_at = None
    # Keep the existing CSV reader offset. If MangoHud resumes appending to
    # the same file, old rows must not be replayed as fresh telemetry.
    self.logging_restart_attempted = False
    self.telemetry_recovery_retry_at = (
      time.monotonic() + TELEMETRY_RECOVERY_RETRY_SECONDS
    )

  def _schedule_telemetry_recovery_retry_locked(self, now, reason):
    self._stop_logging_locked()
    self.logging_started_at = None
    self.logging_started_monotonic = None
    self.last_sample_at = None
    # Preserve the tail offset across a logging restart to avoid reprocessing
    # old rows from the same MangoHud CSV file.
    self.pending_samples = []
    self.logging_restart_attempted = False
    self.telemetry_recovery_retry_at = now + TELEMETRY_RECOVERY_RETRY_SECONDS
    decky_plugin.logger.warning(
      f"Auto TDP telemetry recovery will retry in "
      f"{TELEMETRY_RECOVERY_RETRY_SECONDS:g}s: {reason}"
    )

  def _handle_telemetry_recovery_locked(self, now):
    # In fallback mode, probe periodically rather than writing TDP repeatedly.
    # Once MangoHud produces fresh samples, rebuild the controller at the
    # profile SPL that was restored above and resume normal adaptation.
    if self.logging_started_monotonic is None:
      if (
        self.telemetry_recovery_retry_at is not None
        and now < self.telemetry_recovery_retry_at
      ):
        return

      self.telemetry_recovery_retry_at = None
      self._discover_logging_locked(now)
      if self.logging_started_monotonic is None:
        self.telemetry_recovery_retry_at = now + TELEMETRY_RECOVERY_RETRY_SECONDS
        return
    else:
      self._discover_logging_locked(now)

    self._read_samples_locked(now)

    if self.last_sample_at is None:
      if (
        self.logging_started_monotonic is not None
        and now - self.logging_started_monotonic > LOG_START_TIMEOUT_SECONDS
      ):
        self._schedule_telemetry_recovery_retry_locked(
          now, "MangoHud did not produce FPS samples"
        )
      return

    if now - self.last_sample_at > TELEMETRY_STALE_SECONDS:
      self._schedule_telemetry_recovery_retry_locked(
        now, "MangoHud recovery telemetry became stale"
      )
      return

    if (
      self.minimum_spl is None
      or self.maximum_spl is None
      or self.target_fps is None
    ):
      self._schedule_telemetry_recovery_retry_locked(
        now, "Auto TDP controller limits are unavailable"
      )
      return

    controller = HandheldCompanionStyleController(
      self.minimum_spl,
      self.maximum_spl,
      self.target_fps,
      spl_increment=self.spl_increment,
    )
    restored_spl = (
      self.last_applied_spl
      if self.last_applied_spl is not None
      else self.maximum_spl
    )
    controller.spl = min(
      controller.maximum_spl,
      max(controller.minimum_spl, float(restored_spl)),
    )
    self.controller = controller
    self.enabled = True
    self.telemetry_failure_reason = None
    self.telemetry_recovery_retry_at = None
    self.failure_count = 0
    self.last_control_at = now - CONTROL_INTERVAL_SECONDS - 0.01
    self.session_started_monotonic = now
    decky_plugin.logger.info(
      f"Auto TDP recovered MangoHud telemetry for profile {self.profile_id}; "
      f"resuming at {controller.spl:g} W SPL"
    )
    self._process_samples_locked(now)

  def resume(self):
    """Reapply the profile ceiling after suspend, then reacquire telemetry."""
    with self.lock:
      if not self.enabled or not self.profile:
        return
      self._stop_logging_locked()
      self.logging_started_at = None
      self.logging_started_monotonic = None
      self.session_started_monotonic = time.monotonic()
      self.last_sample_at = None
      self.log_path = None
      self.csv_tail = MangoHudCsvTail()
      self.pending_samples = []
      self.pending_spl = None
      self.last_control_at = time.monotonic()
      self.control_interval_seconds = CONTROL_INTERVAL_SECONDS
      self.logging_restart_attempted = False
      self.no_socket_warned = False

      # Suspend/resume may reset the firmware/SMU limits. Re-establish the
      # profile maximum before the controller resumes making adjustments.
      limits = profile_power_limits(
        self.profile["tdp"],
        self.sppt_offset,
        self.fppt_offset,
      )
      self.last_write_at = time.monotonic()
      try:
        result = cpu_utils.set_tdp(*limits)
        if result is not True:
          raise RuntimeError(
            f"Lenovo WMI did not confirm the resume ceiling (result={result!r})"
          )
        readback = lenovo.read_current_tdp_values()
        actual_spl = readback.get("spl")
        if actual_spl is None:
          raise RuntimeError("Lenovo WMI did not return the resume SPL")
        actual_spl = float(actual_spl)
        self.maximum_spl = min(self.maximum_spl, actual_spl)
        self.controller.maximum_spl = self.maximum_spl
        self.controller.spl = actual_spl
        self.controller.first_sample = True
        self.controller.previous_fps = None
        self.controller.history = deque([0.0] * HISTORY_SIZE, maxlen=HISTORY_SIZE)
        self.controller.setpoint_met_counter = 0
        self.controller.small_dip_counter = 0
        self.last_applied_spl = (
          None if self.write_backend == "ryzenadj_mw" else actual_spl
        )
        if self.write_backend == "ryzenadj_mw":
          # Resume's WMI write takes precedence over RyzenAdj; reapply the live
          # milliwatt setpoint only after the same EC-safe cooldown.
          self.pending_spl = self.controller._quantize(self.controller.spl)
        self.failure_count = 0
      except Exception as error:
        decky_plugin.logger.error(f"Auto TDP could not restore limits after resume: {error}")
        self._restore_profile_after_failure_locked(
          "Could not restore the Auto TDP profile ceiling after resume"
        )
      finally:
        self.last_write_at = time.monotonic()

  def _next_wait_seconds(self):
    """Keep normal telemetry polling light, but wake close to control/write deadlines."""
    with self.lock:
      if not self.enabled:
        if (
          self.owns_profile
          and self.telemetry_failure_reason is not None
          and self.logging_started_monotonic is None
          and self.telemetry_recovery_retry_at is not None
        ):
          remaining = self.telemetry_recovery_retry_at - time.monotonic()
          if remaining > 0:
            return remaining
        return TELEMETRY_POLL_SECONDS

      now = time.monotonic()
      deadlines = []
      if self.pending_samples:
        deadlines.append(
          self.control_interval_seconds - (now - self.last_control_at)
        )
      if self.pending_spl is not None and self.last_write_at:
        deadlines.append(
          MIN_TDP_WRITE_INTERVAL_SECONDS - (now - self.last_write_at)
        )

      positive_deadlines = [value for value in deadlines if value > 0]
      if positive_deadlines:
        return max(0.01, min(TELEMETRY_POLL_SECONDS, min(positive_deadlines)))
      return TELEMETRY_POLL_SECONDS

  def _run(self):
    while True:
      if self.shutdown_event.wait(self._next_wait_seconds()):
        break
      try:
        with self.lock:
          if not self.enabled:
            if self.owns_profile and self.telemetry_failure_reason is not None:
              self._handle_telemetry_recovery_locked(time.monotonic())
            continue
          now = time.monotonic()
          self._discover_logging_locked(now)
          self._read_samples_locked(now)
          self._handle_telemetry_health_locked(now)
          if self.enabled:
            self._process_samples_locked(now)
          if self.enabled:
            self._flush_pending_write_locked()
      except Exception as error:
        decky_plugin.logger.error(f"Auto TDP worker error: {error}")


_service = AutoTdpControllerService()


def start():
  _service.start()


def configure(profile, profile_id="default", retry_after_failure=False):
  if not bool((profile or {}).get("autoTdpEnabled", False)):
    # A changed profile with Auto TDP disabled must stop the previous
    # controller before normal profile application writes its own TDP.
    _service.deactivate_for_manual_write()
    return False

  configured = _service.configure(profile, profile_id, retry_after_failure)
  if configured:
    # Start only after the profile has successfully taken ownership. This
    # also restarts the worker after a previously disabled profile.
    _service.start()
  else:
    # Invalid/incomplete activation must not leave a dormant worker behind.
    _service.stop_worker_if_inactive()
  return configured


def resume():
  _service.resume()


def owns_tdp():
  with _service.lock:
    return bool(_service.owns_profile)


def get_status():
  """Return a compact status snapshot for the Auto TDP UI."""
  with _service.lock:
    if not _service.owns_profile:
      state = "disabled"
    elif _service.telemetry_failure_reason:
      state = "fallback"
    elif _service.logging_started_monotonic is None:
      state = "waiting_for_mangohud"
    elif _service.last_sample_at is None:
      state = "waiting_for_telemetry"
    else:
      state = "active"

    return {
      "state": state,
      "currentSpl": (
        _service.last_applied_spl
        if _service.last_applied_spl is not None
        else (
          _service.controller.spl
          if _service.controller is not None else None
        )
      ),
      "targetFps": _service.target_fps,
      "splIncrement": _service.spl_increment,
      "writeBackend": _service.write_backend,
      "message": _service.telemetry_failure_reason,
    }


def shutdown():
  _service.shutdown()
