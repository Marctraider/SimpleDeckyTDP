import { Dispatch } from "redux";
import {
  activeGameIdSelector,
  getAdvancedOptionsInfoSelector,
  setCurrentGameInfo,
  setEnableTdpProfiles,
  setFixedGpuFrequency,
  setGpuFrequency,
  setGpuMode,
  setReduxTdp,
  setReduxSpptOffset,
  setReduxFpptOffset,
  setFpsLimitEnabled,
  setFpsLimit,
  setFpsLimitMethod,
  setAutoTdpEnabled,
  setAutoTdpTargetFps,
  updateAdvancedOption,
  updateInitialLoad,
  updatePollRate,
  updateTdpProfiles,
} from "./settingsSlice";
import {
  setSetting,
  setPollTdp,
  persistTdp,
  saveTdpProfiles,
} from "../backend/utils";
import { PayloadAction } from "@reduxjs/toolkit";
import { cleanupAction, resumeAction } from "./extraActions";
import { debounce, isEqual } from "lodash";
import { clearPollingInterval, setPolling } from "./pollingMiddleware";
import { PERSIST_DEBOUNCE_MS } from "../utils/constants";

const resetTdpActionTypes = [
  setEnableTdpProfiles.type,
  updateTdpProfiles.type,
  setCurrentGameInfo.type,
  updateInitialLoad.type,
] as string[];

const PROFILE_DOMAIN_FIELDS: Record<string, string[]> = {
  fps: ["fpsLimitEnabled", "fpsLimit", "fpsLimitMethod"],
  tdp: [
    "tdp",
    "spptOffset",
    "fpptOffset",
    "autoTdpEnabled",
    "autoTdpTargetFps",
  ],
  gpu: [
    "gpuMode",
    "minGpuFrequency",
    "maxGpuFrequency",
    "fixedGpuFrequency",
  ],
  cpu_boost: ["cpuBoost"],
  cpu_power: ["powerControls"],
};

const getActiveProfile = (settings: any) => {
  const profileId = settings.enableTdpProfiles
    ? settings.currentGameId
    : "default";
  return (
    settings.tdpProfiles?.[profileId] ??
    settings.tdpProfiles?.default ??
    {}
  );
};

const getChangedProfileDomains = (
  previousState: any,
  nextState: any,
): string[] => {
  const previousProfile = getActiveProfile(previousState.settings ?? {});
  const nextProfile = getActiveProfile(nextState.settings ?? {});

  return Object.entries(PROFILE_DOMAIN_FIELDS)
    .filter(([, fields]) =>
      fields.some(
        (field) =>
          !isEqual(previousProfile[field], nextProfile[field]),
      ),
    )
    .map(([domain]) => domain);
};

const debouncedPersistTdp = debounce(persistTdp, PERSIST_DEBOUNCE_MS);

interface PersistProfileArgs {
  state: { settings: { tdpProfiles: Record<string, unknown> } };
  activeGameId: string;
  advancedState: Record<string, unknown>;
  applyDomains: string[];
}

type PersistProfileInput = Omit<PersistProfileArgs, "applyDomains">;

const persistProfileDomains = ({
  state,
  activeGameId,
  advancedState,
  applyDomains,
}: PersistProfileArgs) => {
  return saveTdpProfiles({
    tdpProfiles: state.settings.tdpProfiles,
    currentGameId: activeGameId,
    advanced: advancedState,
    applyDomains,
  });
};

const debouncedPersistGpu = debounce(
  (args: PersistProfileInput) =>
    persistProfileDomains({ ...args, applyDomains: ["gpu"] }),
  PERSIST_DEBOUNCE_MS,
);

const debouncedPersistFps = debounce(
  (args: PersistProfileInput) =>
    persistProfileDomains({ ...args, applyDomains: ["fps"] }),
  PERSIST_DEBOUNCE_MS,
);

const debouncedPersistAutoTdp = debounce(
  (args: PersistProfileInput) =>
    persistProfileDomains({ ...args, applyDomains: ["tdp"] }),
  PERSIST_DEBOUNCE_MS,
);

// eslint-disable-next-line @typescript-eslint/no-explicit-any
export const settingsMiddleware =
  (store: { getState: () => any }) =>
  (dispatch: Dispatch) =>
  (action: PayloadAction<unknown>) => {
    const previousState = store.getState();
    const result = dispatch(action);

    const state = store.getState();

    const { advancedState } = getAdvancedOptionsInfoSelector(state);

    const activeGameId = activeGameIdSelector(state);

    if (action.type === resumeAction.type) {
      // pollTdp simply tells backend to set TDP according to settings.json
      setPollTdp({ currentGameId: activeGameId });
    }

    const persistProfileArgs = {
      state,
      activeGameId,
      advancedState,
    };

    if (
      action.type === setGpuMode.type ||
      action.type === setGpuFrequency.type ||
      action.type === setFixedGpuFrequency.type
    ) {
      debouncedPersistGpu(persistProfileArgs);
    }

    if (
      action.type === setFpsLimitEnabled.type ||
      action.type === setFpsLimit.type ||
      action.type === setFpsLimitMethod.type
    ) {
      debouncedPersistFps(persistProfileArgs);
    }

    if (
      action.type === setAutoTdpEnabled.type ||
      action.type === setAutoTdpTargetFps.type
    ) {
      debouncedPersistAutoTdp(persistProfileArgs);
    }

    if (
      action.type === setReduxTdp.type ||
      action.type === setReduxSpptOffset.type ||
      action.type === setReduxFpptOffset.type
    ) {
      const activeProfile =
        state.settings.tdpProfiles[activeGameId] ||
        state.settings.tdpProfiles.default;
      debouncedPersistTdp({
        tdp: activeProfile.tdp,
        spptOffset: activeProfile.spptOffset ?? 0,
        fpptOffset: activeProfile.fpptOffset ?? 0,
        gameId: activeGameId,
      });
    }

    if (action.type === updatePollRate.type) {
      // action.type == number (rate in ms)
      setSetting({
        name: "pollRate",
        value: action.payload,
      });
      setPolling();
    }

    if (action.type === updateAdvancedOption.type) {
      setPolling();
    }

    if (resetTdpActionTypes.includes(action.type)) {
      // Initial load must apply the selected profile once. For later profile
      // transitions or profile edits, apply only the domains whose values
      // actually changed; an FPS-only difference must not rewrite hardware.
      const applyDomains =
        action.type === updateInitialLoad.type
          ? undefined
          : getChangedProfileDomains(previousState, state);

      saveTdpProfiles({
        tdpProfiles: state.settings.tdpProfiles,
        currentGameId: activeGameId,
        advanced: advancedState,
        applyDomains,
      });
      setPolling();
    }

    if (action.type === cleanupAction.type) {
      clearPollingInterval();
    }

    return result;
  };
