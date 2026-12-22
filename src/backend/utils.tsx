import { callable, call } from "@decky/api";
import { IS_DESKTOP } from "../components/atoms/DeckyFrontendLib";
import { PowerControlInfo, SchedExtInfo, SchedExtPowerProfileId } from "../utils/constants";

export enum Devices {
  LEGION_GO = "83E1",
  LEGION_GO_2_Z2_EXTREME = "83N0",
  LEGION_GO_2_Z2 = "83N1",
  LEGION_GO_S_Z2_GO = "83L3",
  LEGION_GO_S_Z1_EXTREME = "83N6",
  ROG_ALLY = "ROG Ally RC71",
  ROG_ALLY_X = "ROG Ally X RC72",
  MINISFORUM_V3 = "V3",
  GPD_WM2 = "G1619-04",
  GPD_WIN4 = "G1618-04",
  ASUS_FLOW_Z13 = "ROG Flow Z13 GZ302EA_GZ302EA",
  ASUS_FLOW_Z13_SHORT = "ROG Flow Z13 GZ302",
  STEAM_DECK_LCD = "Jupiter",
  STEAM_DECK_OLED = "Galileo",
}

export enum AdvancedOptionsEnum {
  ENABLE_TDP_CONTROL = "enableTdpControl",
  ENABLE_GPU_CONTROL = "enableGpuControl",
  ENABLE_APU_SLOW_LIMIT = "enableApuSlowLimit",
  ENABLE_POWER_CONTROL = "enablePowercontrol",
  ENABLE_BACKGROUND_POLLING = "enableBackgroundPolling",
  ENABLE_AUTOMATIC_CPU_MANAGEMENT = "enableAutomaticEppManagement",
  MAX_TDP_ON_GAME_PROFILE_CHANGE = "maxTdpOnGameProfileChange",
  AC_POWER_PROFILES = "acPowerProfiles",
  USE_PLATFORM_PROFILE = "platformProfile",
  ENABLE_CHARGE_LIMIT = "enableChargeLimit",
  CHARGE_LIMIT = "chargeLimit",
  ENABLE_MAX_TDP_OVERRIDE = "enableMaxTdpOverride",
}

export enum AdvancedOptionsType {
  BOOLEAN = "boolean",
  NUMBER_RANGE = "number_range",
}

export enum RogAllyAdvancedOptions {
  USE_PLATFORM_PROFILE = "platformProfile",
  USE_WMI = "useWmi",
  USE_EXTREME_POWERSAVE = "useExtremePowersave",
}

export enum SteamDeckAdvancedOptions {
  DECK_CUSTOM_TDP_LIMITS = "deckCustomTdpLimits",
  DECK_CUSTOM_GPU_MAX_ENABLED = "deckCustomGpuMaxEnabled",
  DECK_CUSTOM_GPU_MAX = "deckCustomGpuMax",
}

export const DesktopAdvancedOptions = [
  AdvancedOptionsEnum.ENABLE_TDP_CONTROL,
  AdvancedOptionsEnum.ENABLE_GPU_CONTROL,
  AdvancedOptionsEnum.ENABLE_APU_SLOW_LIMIT,
  AdvancedOptionsEnum.ENABLE_POWER_CONTROL,
  AdvancedOptionsEnum.AC_POWER_PROFILES,
  AdvancedOptionsEnum.ENABLE_BACKGROUND_POLLING,
  AdvancedOptionsEnum.ENABLE_AUTOMATIC_CPU_MANAGEMENT,
  AdvancedOptionsEnum.CHARGE_LIMIT,
  AdvancedOptionsEnum.ENABLE_CHARGE_LIMIT,
  RogAllyAdvancedOptions.USE_PLATFORM_PROFILE,
  RogAllyAdvancedOptions.USE_WMI,
  RogAllyAdvancedOptions.USE_EXTREME_POWERSAVE,
  SteamDeckAdvancedOptions.DECK_CUSTOM_TDP_LIMITS,
  SteamDeckAdvancedOptions.DECK_CUSTOM_GPU_MAX_ENABLED,
  SteamDeckAdvancedOptions.DECK_CUSTOM_GPU_MAX,
] as string[];

export enum GpuModes {
  BATTERY = "BATTERY",
  BALANCE = "BALANCE",
  RANGE = "RANGE",
  FIXED = "FIXED",
}

export enum ServerAPIMethods {
  SET_SETTING = "set_setting",
  GET_SETTINGS = "get_settings",
  GET_LENOVO_TDP_STATUS = "get_lenovo_tdp_status",
  GET_AUTO_TDP_STATUS = "get_auto_tdp_status",
  LOG_INFO = "log_info",
  SET_TDP = "set_tdp",
  SAVE_TDP = "save_tdp",
  POLL_TDP = "poll_tdp",
  PERSIST_TDP = "persist_tdp",
  PERSIST_GPU = "persist_gpu",
  ON_RESUME = "on_resume",
  OTA_UPDATE = "ota_update",
  PERSIST_CPU_BOOST = "persist_cpu_boost",
  SET_VALUES_FOR_GAME_ID = "set_values_for_game_id",
  SET_POWER_GOVERNOR = "set_power_governor",
  SET_EPP = "set_epp",
  GET_POWER_CONTROL_INFO = "get_power_control_info",
  GET_CURRENT_EPP = "get_current_epp",
  GET_CURRENT_POWER_GOVERNOR = "get_current_power_governor",
  GET_SCHED_EXT_INFO = "get_sched_ext_info",
  APPLY_SCHED_EXT_PROFILE = "apply_sched_ext_profile",
  GET_IS_STEAM_RUNNING = "is_steam_running",
  GET_SUPPORTS_CUSTOM_AC_POWER_MANAGEMENT = "supports_custom_ac_power_management",
  GET_CURRENT_AC_POWER_STATUS = "get_ac_power_status",
  SET_MAX_TDP = "set_max_tdp",
  GET_LATEST_VERSION_NUM = "get_latest_version_num",
  RESET_SETTINGS = "reset_settings",
}

export const getSettings = callable<[], unknown>(ServerAPIMethods.GET_SETTINGS);

export type LenovoTdpStatus = {
  available: boolean;
  values: { spl: number | null; sppt: number | null; fppt: number | null };
  minimum: { spl: number | null; sppt: number | null; fppt: number | null };
  maximum: { spl: number | null; sppt: number | null; fppt: number | null };
  profile: string | null;
};

export const getLenovoTdpStatus = callable<[], LenovoTdpStatus>(
  ServerAPIMethods.GET_LENOVO_TDP_STATUS,
);

export type AutoTdpStatus = {
  state:
    | "disabled"
    | "waiting_for_mangohud"
    | "waiting_for_telemetry"
    | "active"
    | "fallback";
  currentSpl: number | null;
  targetFps: number;
  splIncrement: number;
  writeBackend: "ryzenadj_mw" | "lenovo_wmi";
  message: string | null;
};

export const getAutoTdpStatus = callable<[], AutoTdpStatus>(
  ServerAPIMethods.GET_AUTO_TDP_STATUS,
);

export const setSetting = ({
  name,
  value,
}: {
  name: string;
  value: unknown;
}) => {
  if (IS_DESKTOP) {
    return call(ServerAPIMethods.SET_SETTING, { name, value });
  }

  return call(ServerAPIMethods.SET_SETTING, name, value);
};
export const onResume = callable(ServerAPIMethods.ON_RESUME);

export const setPollTdp = ({ currentGameId }: { currentGameId: string }) => {
  if (IS_DESKTOP) {
    return call(ServerAPIMethods.POLL_TDP, { currentGameId });
  }

  return call(ServerAPIMethods.POLL_TDP, currentGameId);
};
export const setMaxTdp = callable(ServerAPIMethods.SET_MAX_TDP);
export const isSteamRunning = callable(ServerAPIMethods.GET_IS_STEAM_RUNNING);

export const logInfo = ({ info }: { info: unknown }) => {
  if (info instanceof Error) {
    const errorInfo = JSON.stringify(info, Object.getOwnPropertyNames(info));
    return call(ServerAPIMethods.LOG_INFO, { info: errorInfo });
  }

  return call(ServerAPIMethods.LOG_INFO, { info });
};

export const saveTdpProfiles = ({
  tdpProfiles,
  currentGameId,
  advanced,
  applyDomains,
}: {
  tdpProfiles: Record<string, unknown>;
  currentGameId: string;
  advanced: Record<string, unknown>;
  applyDomains?: string[];
}) => {
  if (IS_DESKTOP) {
    return call(ServerAPIMethods.SAVE_TDP, {
      tdpProfiles,
      currentGameId,
      advanced,
      applyDomains,
    });
  }
  if (applyDomains) {
    return call(
      ServerAPIMethods.SAVE_TDP,
      tdpProfiles,
      currentGameId,
      advanced,
      applyDomains,
    );
  }
  return call(ServerAPIMethods.SAVE_TDP, tdpProfiles, currentGameId, advanced);
};

export const getLatestVersionNum = callable(
  ServerAPIMethods.GET_LATEST_VERSION_NUM,
);

export const otaUpdate = callable(ServerAPIMethods.OTA_UPDATE);

export const resetSettings = callable(ServerAPIMethods.RESET_SETTINGS);

export const getPowerControlInfo = callable<[], PowerControlInfo>(
  ServerAPIMethods.GET_POWER_CONTROL_INFO,
);

export const getCurrentEpp = callable<[], string | null>(
  ServerAPIMethods.GET_CURRENT_EPP,
);

export const getCurrentPowerGovernor = callable<[], string | null>(
  ServerAPIMethods.GET_CURRENT_POWER_GOVERNOR,
);

export const getSchedExtInfo = callable<[], SchedExtInfo>(
  ServerAPIMethods.GET_SCHED_EXT_INFO,
);

export const applySchedExtProfile = ({
  powerProfileId,
}: {
  powerProfileId: SchedExtPowerProfileId;
}) => {
  if (IS_DESKTOP) {
    return call(ServerAPIMethods.APPLY_SCHED_EXT_PROFILE, { powerProfileId });
  }

  return call(ServerAPIMethods.APPLY_SCHED_EXT_PROFILE, powerProfileId);
};

export const getSupportsCustomAcPower = callable(
  ServerAPIMethods.GET_SUPPORTS_CUSTOM_AC_POWER_MANAGEMENT,
);

export const getCurrentAcPowerStatus = callable(
  ServerAPIMethods.GET_CURRENT_AC_POWER_STATUS,
);

export const setPowerGovernor = ({
  powerGovernorInfo,
  gameId,
}: {
  powerGovernorInfo: { powerGovernor: string; scalingDriver: string };
  gameId: string;
}) => {
  if (IS_DESKTOP) {
    return call(ServerAPIMethods.SET_POWER_GOVERNOR, {
      powerGovernorInfo,
      gameId,
    });
  }

  return call(ServerAPIMethods.SET_POWER_GOVERNOR, powerGovernorInfo, gameId);
};

export const setEpp = ({
  eppInfo,
  gameId,
}: {
  eppInfo: { epp: string; scalingDriver: string };
  gameId: string;
}) => {
  if (IS_DESKTOP) {
    return call(ServerAPIMethods.SET_EPP, { eppInfo, gameId });
  }

  return call(ServerAPIMethods.SET_EPP, eppInfo, gameId);
};

export const persistTdp = ({
  tdp,
  spptOffset,
  fpptOffset,
  gameId,
}: {
  tdp: number;
  spptOffset: number;
  fpptOffset: number;
  gameId: string;
}) => {
  if (IS_DESKTOP) {
    return call(ServerAPIMethods.PERSIST_TDP, { tdp, spptOffset, fpptOffset, gameId });
  }

  return call(ServerAPIMethods.PERSIST_TDP, tdp, spptOffset, fpptOffset, gameId);
};

export const setValuesForGameId = ({ gameId }: { gameId: string }) => {
  if (IS_DESKTOP) {
    return call(ServerAPIMethods.SET_VALUES_FOR_GAME_ID, { gameId });
  }

  return call(ServerAPIMethods.SET_VALUES_FOR_GAME_ID, gameId);
};

export const persistGpu = ({
  minGpuFrequency,
  maxGpuFrequency,
  gameId,
}: {
  minGpuFrequency: number;
  maxGpuFrequency: number;
  gameId: string;
}) => {
  if (IS_DESKTOP) {
    return call(ServerAPIMethods.PERSIST_GPU, {
      minGpuFrequency,
      maxGpuFrequency,
      gameId,
    });
  }

  return call<
    [minGpuFrequency: number, maxGpuFrequency: number, gameId: string],
    void
  >(ServerAPIMethods.PERSIST_GPU, minGpuFrequency, maxGpuFrequency, gameId);
};

export const persistCpuBoost = ({
  cpuBoost,
  gameId,
}: {
  cpuBoost: boolean;
  gameId: string;
}) => {
  if (IS_DESKTOP) {
    return call(ServerAPIMethods.PERSIST_CPU_BOOST, { cpuBoost, gameId });
  }

  return call(ServerAPIMethods.PERSIST_CPU_BOOST, cpuBoost, gameId);
};
