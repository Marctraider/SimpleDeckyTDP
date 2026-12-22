import { useEffect, useState } from "react";
import { useSelector } from "react-redux";
import { getCurrentEpp } from "../../backend/utils";
import { getPowerControlInfoSelector } from "../../redux-modules/settingsSlice";
import {
  PowerControlInfo,
  simpleEppLabels,
  ScalingDrivers,
} from "../../utils/constants";
import { DeckyRow } from "./DeckyFrontendLib";
import t from "../../i18n/i18n";

const EPP_POLL_INTERVAL_MS = 2000;
const EPP_CHANGE_RETRY_INTERVAL_MS = 200;

const formatTitleCase = (value: string) =>
  value.replace(/[-_]/g, " ").replace(/\b\w/g, (letter) => letter.toUpperCase());

const EppMonitor = ({
  powerControlInfo,
}: {
  powerControlInfo: PowerControlInfo;
}) => {
  const { scalingDriver, pstateStatus, eppOptions } = powerControlInfo;
  const epp = useSelector(
    (state: Parameters<ReturnType<typeof getPowerControlInfoSelector>>[0]) =>
      getPowerControlInfoSelector(scalingDriver)(state).epp,
  );
  const powerGovernor = useSelector(
    (state: Parameters<ReturnType<typeof getPowerControlInfoSelector>>[0]) =>
      getPowerControlInfoSelector(scalingDriver)(state).powerGovernor,
  );
  const [currentEpp, setCurrentEpp] = useState<string | null | undefined>(
    undefined,
  );

  const sliderHidden =
    powerGovernor === "performance" &&
    pstateStatus === "active" &&
    (scalingDriver === ScalingDrivers.PSTATE_EPP ||
      scalingDriver === ScalingDrivers.INTEL_PSTATE);

  useEffect(() => {
    let disposed = false;
    let requestInFlight = false;

    const refresh = async (retryUntilExpected: boolean) => {
      if (requestInFlight) return;
      requestInFlight = true;

      try {
        const maxAttempts = retryUntilExpected && epp ? 6 : 1;

        for (let attempt = 0; attempt < maxAttempts; attempt++) {
          const value = await getCurrentEpp();
          if (disposed) return;

          setCurrentEpp(value ?? null);

          if (!epp || value === epp || attempt === maxAttempts - 1) {
            break;
          }

          await new Promise((resolve) =>
            window.setTimeout(resolve, EPP_CHANGE_RETRY_INTERVAL_MS),
          );
        }
      } catch {
        if (!disposed) {
          setCurrentEpp(null);
        }
      } finally {
        requestInFlight = false;
      }
    };

    // Re-check immediately after a profile EPP change and retry briefly while
    // the backend applies the new value. Also read the current value on mount.
    setCurrentEpp(undefined);
    void refresh(true);

    // Keep the monitor live for external policy changes as well.
    const intervalId = window.setInterval(
      () => void refresh(false),
      EPP_POLL_INTERVAL_MS,
    );

    return () => {
      disposed = true;
      window.clearInterval(intervalId);
    };
  }, [epp, scalingDriver]);

  if (!powerControlInfo.supportsEpp || !eppOptions?.length || sliderHidden) {
    return null;
  }

  const unavailable = t("CPU_SYSTEM_INFO_UNAVAILABLE", "Unavailable");
  const reading = t("CPU_SYSTEM_INFO_READING", "Reading...");
  const value =
    currentEpp === undefined
      ? reading
      : currentEpp === null
        ? unavailable
        : currentEpp === "mixed"
          ? t("CPU_SYSTEM_INFO_MIXED", "Mixed across CPU cores")
          : simpleEppLabels[currentEpp] ?? formatTitleCase(currentEpp);

  return (
    <DeckyRow>
      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          width: "100%",
          gap: "12px",
          fontSize: "12px",
          opacity: 0.9,
          padding: "2px 0",
        }}
      >
        <span>{t("CPU_EPP_CURRENT_LABEL", "Current EPP")}</span>
        <strong style={{ textAlign: "right" }}>{value}</strong>
      </div>
    </DeckyRow>
  );
};

export default EppMonitor;
