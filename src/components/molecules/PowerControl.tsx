import EppSlider from "../atoms/EppSlider";
import { CpuFeatureToggles } from "../atoms/CpuFeatureToggles";
import ErrorBoundary from "../ErrorBoundary";
import { useSelector } from "react-redux";
import {
  getAdvancedOptionsInfoSelector,
  getPowerControlInfoSelector,
} from "../../redux-modules/settingsSlice";
import { AdvancedOptionsEnum, getCurrentEpp } from "../../backend/utils";
import { useEffect, useState } from "react";
import { selectPowerControlInfo } from "../../redux-modules/uiSlice";
import { simpleEppLabels } from "../../utils/constants";

import { DeckyRow, DeckySection } from "../atoms/DeckyFrontendLib";
import { useFetchPowerControlInfo } from "../../hooks/useFetchPowerControlInfo";
import t from '../../i18n/i18n';

export const usePowerControlsEnabled = () => {
  const { advancedState } = useSelector(getAdvancedOptionsInfoSelector);

  return advancedState[AdvancedOptionsEnum.ENABLE_POWER_CONTROL];
};

const PowerControl = () => {
  const powerControlInfo = useSelector(selectPowerControlInfo);
  const powerControlsEnabled = usePowerControlsEnabled();
  const fetchPowerControlInfo = useFetchPowerControlInfo();
  const [currentEpp, setCurrentEpp] = useState<string | null | undefined>(undefined);
  const canMonitorEpp = Boolean(
    powerControlsEnabled &&
    powerControlInfo?.powerControlsEnabled &&
    powerControlInfo.eppOptions?.length
  );

  const { powerGovernor, epp } = useSelector(
    getPowerControlInfoSelector(powerControlInfo?.scalingDriver)
  );

  useEffect(() => {
    fetchPowerControlInfo();
  }, [powerGovernor, epp, powerControlsEnabled]);

  useEffect(() => {
    if (!canMonitorEpp) {
      setCurrentEpp(undefined);
      return;
    }

    let disposed = false;
    let requestInFlight = false;

    const refreshCurrentEpp = async () => {
      if (requestInFlight) return;
      requestInFlight = true;

      try {
        const value = await getCurrentEpp();
        if (!disposed) {
          setCurrentEpp(value ?? null);
        }
      } catch {
        if (!disposed) {
          setCurrentEpp(null);
        }
      } finally {
        requestInFlight = false;
      }
    };

    void refreshCurrentEpp();
    const intervalId = window.setInterval(() => {
      void refreshCurrentEpp();
    }, 1500);

    return () => {
      disposed = true;
      window.clearInterval(intervalId);
    };
  }, [canMonitorEpp]);

  const currentEppLabel =
    currentEpp === undefined
      ? t("CPU_EPP_READING", "Reading...")
      : currentEpp === null
        ? t("CPU_EPP_UNAVAILABLE", "Unavailable")
        : currentEpp === "mixed"
          ? t("CPU_EPP_MIXED", "Mixed across CPU cores")
          : simpleEppLabels[currentEpp] ?? currentEpp.replace(/_/g, " ");

  if (!powerControlInfo) {
    return null;
  }

  if (!powerControlInfo.powerControlsEnabled) {
    return null;
  }

  return (
    <DeckySection title={t('CPU_CONTROLS_TITLE', 'CPU Controls')}>
      {powerControlInfo.supportsCpuBoost && <CpuFeatureToggles />}
      <DeckyRow>
        <ErrorBoundary title="Epp Dropdown">
          <EppSlider powerControlInfo={powerControlInfo} />
        </ErrorBoundary>
      </DeckyRow>
      {powerControlInfo.eppOptions?.length > 0 && (
        <DeckyRow>
          <div
            style={{
              display: "flex",
              justifyContent: "space-between",
              alignItems: "center",
              width: "100%",
              fontSize: "12px",
              opacity: 0.9,
              padding: "2px 0",
            }}
          >
            <span>{t("CPU_EPP_CURRENT_LABEL", "Current EPP")}</span>
            <strong>{currentEppLabel}</strong>
          </div>
        </DeckyRow>
      )}
    </DeckySection>
  );
};

export default PowerControl;
