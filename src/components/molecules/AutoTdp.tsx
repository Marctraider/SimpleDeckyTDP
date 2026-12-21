import { useEffect, useState } from "react";
import { useDispatch, useSelector } from "react-redux";
import {
  activeTdpProfileSelector,
  setAutoTdpEnabled,
  setAutoTdpTargetFps,
} from "../../redux-modules/settingsSlice";
import {
  DeckyRow,
  DeckySection,
  DeckySlider,
  DeckyToggle,
} from "../atoms/DeckyFrontendLib";
import t from "../../i18n/i18n";
import { AutoTdpStatus, getAutoTdpStatus } from "../../backend/utils";

const AutoTdp = () => {
  const dispatch = useDispatch();
  const { tdpProfile } = useSelector(activeTdpProfileSelector);

  const enabled = Boolean(tdpProfile?.autoTdpEnabled ?? false);
  const targetFps = Number(tdpProfile?.autoTdpTargetFps ?? 60);
  const [status, setStatus] = useState<AutoTdpStatus | null>(null);

  useEffect(() => {
    let disposed = false;
    let requestInFlight = false;

    if (!enabled) {
      setStatus(null);
      return;
    }

    const refreshStatus = async () => {
      if (requestInFlight) return;
      requestInFlight = true;
      try {
        const nextStatus = await getAutoTdpStatus();
        if (!disposed) setStatus(nextStatus);
      } catch {
        if (!disposed) setStatus(null);
      } finally {
        requestInFlight = false;
      }
    };

    void refreshStatus();
    const intervalId = window.setInterval(() => {
      void refreshStatus();
    }, 1500);

    return () => {
      disposed = true;
      window.clearInterval(intervalId);
    };
  }, [enabled]);

  const statusLabel = !enabled
    ? null
    : status?.state === "active"
      ? `Active · ${Number(status.currentSpl ?? 0).toFixed(1)} W SPL · ${status.splIncrement.toFixed(1)} W steps (${status.writeBackend === "ryzenadj_mw" ? "RyzenAdj" : "Lenovo WMI"})`
      : status?.state === "waiting_for_mangohud"
        ? "Waiting for Gamescope mangoapp telemetry; holding the profile SPL."
        : status?.state === "waiting_for_telemetry"
          ? "MangoHud logging started; waiting for FPS samples."
          : status?.state === "fallback"
            ? `Telemetry unavailable; holding profile SPL. ${status.message ?? ""}`
            : status?.state === "disabled"
              ? "Auto TDP could not take control; the fixed profile TDP is in use."
              : "Starting Auto TDP…";

  return (
    <DeckySection title={t("AUTO_TDP_TITLE", "Auto TDP")}>
      <DeckyRow>
        <DeckyToggle
          label={t("AUTO_TDP_ENABLE", "Enable Auto TDP")}
          checked={enabled}
          onChange={(value: boolean) => dispatch(setAutoTdpEnabled(value))}
          description={t(
            "AUTO_TDP_DESCRIPTION",
            "Automatically adjusts sustained TDP to maintain the target FPS using Gamescope's mangoapp CSV telemetry in Steam Game Mode. No per-game MangoHud launch option is required. RyzenAdj is required for granular 0.1 W steps; without it, Auto TDP still works via Lenovo WMI but uses the firmware's coarser step size.",
          )}
          highlightOnFocus
        />
      </DeckyRow>
      {enabled && statusLabel && (
        <DeckyRow>
          <div
            style={{
              width: "100%",
              fontSize: "12px",
              opacity: 0.9,
              padding: "2px 0",
            }}
          >
            {statusLabel}
          </div>
        </DeckyRow>
      )}
      {enabled && (
        <DeckyRow>
          <DeckySlider
            label={t("AUTO_TDP_TARGET_FPS", "Target FPS")}
            value={targetFps}
            min={5}
            max={144}
            step={1}
            valueSuffix=" FPS"
            showValue
            validValues="range"
            bottomSeparator="none"
            onChange={(value: number) => dispatch(setAutoTdpTargetFps(value))}
          />
        </DeckyRow>
      )}
    </DeckySection>
  );
};

export default AutoTdp;
