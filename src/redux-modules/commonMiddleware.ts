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
  updateSchedExtProfile,
  updateInitialLoad,
  setAcPower,
} from "./settingsSlice";
import {
  setSetting,
  setPollTdp,
  persistCpuBoost,
  setEpp,
  setPowerGovernor,
  applySchedExtProfile,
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

    const activePowerProfileId =
      typeof state.settings.isAcPower === "boolean"
        ? state.settings.isAcPower
          ? "ac"
          : "dc"
        : null;

    if (action.type === updateSchedExtProfile.type) {
      const persistProfiles = Promise.resolve(
        setSetting({
          name: "schedExtProfiles",
          value: state.settings.schedExtProfiles,
        }),
      );

      const requestedProfileId = (
        action.payload as { powerProfileId: "ac" | "dc" }
      ).powerProfileId;

      if (activePowerProfileId && requestedProfileId === activePowerProfileId) {
        void persistProfiles
          .then(() =>
            applySchedExtProfile({ powerProfileId: activePowerProfileId }),
          )
          .catch((error) =>
            console.error("Failed to persist/apply sched-ext profile", error),
          );
      } else {
        void persistProfiles.catch((error) =>
          console.error("Failed to persist sched-ext profiles", error),
        );
      }
    }

    // Re-apply once settings are loaded, then only when the physical power
    // source changes. Game-specific profiles all share these global AC/DC
    // scheduler choices, so ordinary game switches do not restart sched-ext.
    if (
      (action.type === setAcPower.type && activePowerProfileId !== null) ||
      (action.type === updateInitialLoad.type && activePowerProfileId !== null)
    ) {
      void applySchedExtProfile({
        powerProfileId: activePowerProfileId,
      }).catch((error) =>
        console.error("Failed to apply active sched-ext profile", error),
      );
    }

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
