import { FC, memo } from "react";
import TdpRange from "./components/molecules/TdpRange";
import { TdpSlider } from "./components/molecules/TdpSlider";
import { PollTdp } from "./components/molecules/PollTdp";
import { store } from "./redux-modules/store";
import { Provider, useSelector } from "react-redux";
import { TdpProfiles } from "./components/molecules/TdpProfiles";
import { useIsInitiallyLoading } from "./hooks/useInitialState";
import Gpu from "./components/molecules/Gpu";
import AdvancedOptions from "./components/molecules/AdvancedOptions";
import OtaUpdates from "./components/molecules/OtaUpdates";
import ErrorBoundary from "./components/ErrorBoundary";
import PowerControl from "./components/molecules/PowerControl";
import MangoHudFpsLimiter from "./components/molecules/MangoHudFpsLimiter";
import AutoTdp from "./components/molecules/AutoTdp";
import SchedExt from "./components/molecules/SchedExt";
import { DeckySection } from "./components/atoms/DeckyFrontendLib";
import { useIsDesktop } from "./hooks/desktopHooks";
import { AdvancedOptionsEnum } from "./backend/utils";
import { useAdvancedOption } from "./hooks/useAdvanced";
import { supportsAutoTdpSelector } from "./redux-modules/settingsSlice";

const App: FC = memo(({}) => {
  // The Decky entrypoint owns the single initial settings fetch.
  const loading = useIsInitiallyLoading();

  const isDesktop = useIsDesktop();
  const gpuControlEnabled = useAdvancedOption(
    AdvancedOptionsEnum.ENABLE_GPU_CONTROL
  );
  const supportsAutoTdp = useSelector(supportsAutoTdpSelector);

  return (
    <>
      {!loading && (
        <>
          <DeckySection>
            <TdpProfiles isDesktop={isDesktop} />
            <TdpSlider />
            {gpuControlEnabled && <Gpu />}
          </DeckySection>
          <PowerControl />
          <MangoHudFpsLimiter />
          {supportsAutoTdp && <AutoTdp />}
          <SchedExt />
          <>
            <TdpRange />
            <PollTdp />
          </>
          <AdvancedOptions />
          {!isDesktop && (
            <ErrorBoundary title="OTA Updates">
              <OtaUpdates />
            </ErrorBoundary>
          )}
        </>
      )}
    </>
  );
});

const AppContainer: FC = ({}) => {
  return (
    <Provider store={store}>
      <ErrorBoundary title="App">
        <App />
      </ErrorBoundary>
    </Provider>
  );
};

export default AppContainer;
