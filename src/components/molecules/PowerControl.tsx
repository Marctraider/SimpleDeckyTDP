import EppSlider from "../atoms/EppSlider";
import SystemInfo from "../atoms/SystemInfo";
import { CpuFeatureToggles } from "../atoms/CpuFeatureToggles";
import ErrorBoundary from "../ErrorBoundary";
import { useSelector } from "react-redux";
import { getAdvancedOptionsInfoSelector } from "../../redux-modules/settingsSlice";
import { AdvancedOptionsEnum } from "../../backend/utils";
import { selectPowerControlInfo } from "../../redux-modules/uiSlice";
import { DeckyRow, DeckySection } from "../atoms/DeckyFrontendLib";
import { useFetchPowerControlInfo } from "../../hooks/useFetchPowerControlInfo";
import { useEffect } from "react";
import t from '../../i18n/i18n';

export const usePowerControlsEnabled = () => {
  const { advancedState } = useSelector(getAdvancedOptionsInfoSelector);
  return Boolean(advancedState[AdvancedOptionsEnum.ENABLE_POWER_CONTROL]);
};

const PowerControl = () => {
  const powerControlInfo = useSelector(selectPowerControlInfo);
  const powerControlsEnabled = usePowerControlsEnabled();
  const fetchPowerControlInfo = useFetchPowerControlInfo();

  useEffect(() => {
    fetchPowerControlInfo();
  }, [powerControlsEnabled]);

  if (!powerControlInfo) {
    return null;
  }

  return (
    <>
      <SystemInfo powerControlInfo={powerControlInfo} />
      {powerControlsEnabled && powerControlInfo.powerControlsEnabled && (
        <DeckySection title={t('CPU_CONTROLS_TITLE', 'CPU Controls')}>
          {powerControlInfo.supportsCpuBoost && <CpuFeatureToggles />}
          <DeckyRow>
            <ErrorBoundary title="Epp Dropdown">
              <EppSlider powerControlInfo={powerControlInfo} />
            </ErrorBoundary>
          </DeckyRow>
        </DeckySection>
      )}
    </>
  );
};

export default PowerControl;
