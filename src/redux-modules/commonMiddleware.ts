import { Dispatch } from "redux";
import {
  activeGameIdSelector,
  getAdvancedOptionsInfoSelector,
  setCpuBoost,
  setEnableTdpProfiles,
  updateAdvancedOption,
  updateEpp,
  updateMaxTdp,
  updateMinTdp,
  updatePowerGovernor,
} from "./settingsSlice";
import {
  setSetting,
  setPollTdp,
  persistCpuBoost,
  setEpp,
  setPowerGovernor,
} from "../backend/utils";
import { PayloadAction } from "@reduxjs/toolkit";

// eslint-disable-next-line @typescript-eslint/no-explicit-any
export const commonMiddleware =
  (store: { getState: () => any }) =>
  (dispatch: Dispatch) =>
  (action: PayloadAction<unknown>) => {
    const result = dispatch(action);

    const state = store.getState();

    const activeGameId = activeGameIdSelector(state);

    if (action.type === setEnableTdpProfiles.type) {
      setSetting({
        name: "enableTdpProfiles",
        value: action.payload,
      });
    }
    if (action.type === updateMinTdp.type) {
      void Promise.resolve(setSetting({
        name: "minTdp",
        value: action.payload,
      })).then(() => setPollTdp({ currentGameId: activeGameId }))
        .catch((error) => console.error("Failed to apply the updated TDP minimum", error));
    }

    if (action.type === updatePowerGovernor.type) {
      setPowerGovernor({
        powerGovernorInfo: action.payload as {
          powerGovernor: string;
          scalingDriver: string;
        },
        gameId: activeGameId,
      });
    }

    if (action.type === updateEpp.type) {
      setEpp({
        eppInfo: action.payload as { epp: string; scalingDriver: string },
        gameId: activeGameId,
      });
    }

    if (action.type === updateMaxTdp.type) {
      void Promise.resolve(setSetting({
        name: "maxTdp",
        value: action.payload,
      })).then(() => setPollTdp({ currentGameId: activeGameId }))
        .catch((error) => console.error("Failed to apply the updated TDP maximum", error));
    }

    if (action.type === updateAdvancedOption.type) {
      const { advancedState } = getAdvancedOptionsInfoSelector(state);
      setSetting({
        name: "advanced",
        value: advancedState,
      });
    }

    if (action.type === setCpuBoost.type) {
      persistCpuBoost({
        cpuBoost: action.payload as boolean,
        gameId: activeGameId,
      });
    }

    return result;
  };
