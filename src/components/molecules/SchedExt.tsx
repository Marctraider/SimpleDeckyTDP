import { useEffect, useState } from "react";
import { useDispatch, useSelector } from "react-redux";
import {
  acPowerSelector,
  schedExtProfilesSelector,
  updateSchedExtProfile,
} from "../../redux-modules/settingsSlice";
import {
  getSchedExtInfo,
} from "../../backend/utils";
import {
  SchedExtInfo,
  SchedExtPowerProfileId,
  SchedExtProfile,
} from "../../utils/constants";
import {
  DeckyDropdownItem,
  DeckyRow,
  DeckySection,
} from "../atoms/DeckyFrontendLib";

const STATUS_POLL_INTERVAL_MS = 10000;

const MODE_LABELS: Record<number, string> = {
  0: "Auto",
  1: "Gaming",
  2: "Powersave",
  3: "Lowlatency",
  4: "Server",
};

const POWER_PROFILES: {
  id: SchedExtPowerProfileId;
  title: string;
}[] = [
  { id: "dc", title: "Battery / DC" },
  { id: "ac", title: "Plugged in / AC" },
];

const SchedExt = () => {
  const dispatch = useDispatch();
  const profiles = useSelector(schedExtProfilesSelector);
  const isAcPower = useSelector(acPowerSelector);
  const activeProfileId: SchedExtPowerProfileId | null =
    typeof isAcPower === "boolean" ? (isAcPower ? "ac" : "dc") : null;
  const activeProfile = activeProfileId ? profiles[activeProfileId] : null;
  const [info, setInfo] = useState<SchedExtInfo | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let disposed = false;
    let requestInFlight = false;

    const refresh = async () => {
      if (requestInFlight) return;
      requestInFlight = true;
      try {
        const nextInfo = await getSchedExtInfo();
        if (!disposed) setInfo(nextInfo);
      } catch (error) {
        if (!disposed) {
          setInfo({
            available: false,
            error: error instanceof Error ? error.message : String(error),
            supportedSchedulers: [],
            schedulerModes: {},
            currentScheduler: "unknown",
            currentMode: 0,
            currentModeLabel: MODE_LABELS[0],
            defaultScheduler: "unknown",
            defaultMode: 0,
            defaultModeLabel: MODE_LABELS[0],
            kernelState: "unavailable",
            kernelScheduler: null,
            kernelEnabled: false,
            kernelMatchesLoader: false,
            lastApplyError: null,
          });
        }
      } finally {
        requestInFlight = false;
        if (!disposed) setLoading(false);
      }
    };

    void refresh();
    void refresh();
    const refreshAfterApplyId = window.setTimeout(() => {
      void refresh();
    }, 2500);
    const intervalId = window.setInterval(() => {
      void refresh();
    }, STATUS_POLL_INTERVAL_MS);

    return () => {
      disposed = true;
      window.clearTimeout(refreshAfterApplyId);
      window.clearInterval(intervalId);
    };
  }, [activeProfileId, activeProfile?.scheduler, activeProfile?.mode]);

  const setProfile = (
    powerProfileId: SchedExtPowerProfileId,
    profile: SchedExtProfile,
  ) => {
    dispatch(
      updateSchedExtProfile({
        powerProfileId,
        scheduler: profile.scheduler,
        mode: profile.mode,
      }),
    );
  };

  const getProfileStatus = (profileId: SchedExtPowerProfileId) => {
    if (!info) return loading ? "Reading sched-ext status…" : "Status unavailable";
    if (!info.available) {
      return info.error || "scx_loader is unavailable";
    }
    if (profileId !== activeProfileId) {
      return "Saved; applies automatically when this power source is active";
    }
    if (info.lastApplyError) {
      return `Apply failed: ${info.lastApplyError}`;
    }

    const profile = profiles[profileId];
    const expectedScheduler =
      profile.scheduler === "system"
        ? info.defaultScheduler
        : profile.scheduler;
    const expectedMode =
      profile.scheduler === "system" ? info.defaultMode : profile.mode;

    const noSchedulerExpected =
      expectedScheduler === "unknown" &&
      !info.kernelEnabled &&
      info.currentScheduler === "unknown";

    if (
      noSchedulerExpected ||
      (info.kernelEnabled &&
        info.kernelMatchesLoader &&
        normalizeSchedulerName(info.currentScheduler) ===
          normalizeSchedulerName(expectedScheduler) &&
        info.currentMode === expectedMode)
    ) {
      if (noSchedulerExpected) {
        return "Inactive: no sched-ext scheduler is running, matching the system default";
      }
      return `Active: ${info.kernelScheduler || info.currentScheduler} · ${MODE_LABELS[info.currentMode] || "Unknown"} (kernel confirms scheduler; scx_loader reports profile)`;
    }

    const kernelStatus = info.kernelEnabled
      ? info.kernelScheduler || "scheduler active"
      : info.kernelState;

    return `Waiting for requested scheduler · Kernel: ${kernelStatus} · Loader: ${info.currentScheduler} / ${info.currentModeLabel}`;
  };

  return (
    <DeckySection title="sched-ext Scheduler">
      <DeckyRow>
        <div style={{ fontSize: "12px", opacity: 0.85, padding: "2px 0" }}>
          Choose a scheduler independently for battery and AC power. The
          selection is shared by all game profiles on that power source.
        </div>
      </DeckyRow>
      {POWER_PROFILES.map(({ id, title }) => {
        const profile = profiles[id];
        const schedulerOptions = [
          { data: "system", label: "System default" },
          ...(info?.supportedSchedulers || []).map((scheduler) => ({
            data: scheduler,
            label: scheduler,
          })),
        ];
        const schedulerModes =
          profile.scheduler === "system"
            ? [0]
            : info?.schedulerModes[profile.scheduler] || [0];
        const modeOptions = schedulerModes.map((mode) => ({
          data: mode,
          label: MODE_LABELS[mode] || `Mode ${mode}`,
        }));
        const selectedMode = schedulerModes.includes(profile.mode)
          ? profile.mode
          : 0;

        return (
          <div key={id}>
            <DeckyRow>
              <div
                style={{
                  width: "100%",
                  fontSize: "13px",
                  fontWeight: 600,
                  padding: "5px 0 2px",
                  opacity: id === activeProfileId ? 1 : 0.75,
                }}
              >
                {title}{id === activeProfileId ? " · Active" : ""}
              </div>
            </DeckyRow>
            <DeckyDropdownItem
              label="Select sched-ext scheduler"
              rgOptions={schedulerOptions}
              selectedOption={profile.scheduler}
              disabled={!info?.available}
              onChange={(option: { data: string }) => {
                const allowedModes =
                  option.data === "system"
                    ? [0]
                    : info?.schedulerModes[option.data] || [0];
                const nextMode = allowedModes.includes(profile.mode)
                  ? profile.mode
                  : 0;
                setProfile(id, {
                  scheduler: option.data,
                  mode: nextMode,
                });
              }}
            />
            {profile.scheduler !== "system" && modeOptions.length > 1 && (
              <DeckyDropdownItem
                label="Select scheduler profile"
                rgOptions={modeOptions}
                selectedOption={selectedMode}
                disabled={!info?.available}
                onChange={(option: { data: number }) => {
                  setProfile(id, {
                    scheduler: profile.scheduler,
                    mode: Number(option.data),
                  });
                }}
              />
            )}
            <DeckyRow>
              <div
                style={{
                  width: "100%",
                  fontSize: "11px",
                  lineHeight: 1.4,
                  opacity: 0.8,
                  padding: "2px 0 6px",
                }}
              >
                {getProfileStatus(id)}
              </div>
            </DeckyRow>
          </div>
        );
      })}
      <DeckyRow>
        <div style={{ fontSize: "11px", opacity: 0.7, padding: "2px 0" }}>
          Scheduler changes are managed by CachyOS scx_loader. If authorization
          is required, the system PolicyKit agent handles the request.
        </div>
      </DeckyRow>
    </DeckySection>
  );
};

const normalizeSchedulerName = (name: string | null | undefined) => {
  if (!name || name === "unknown") return name;
  return name.trim().split("/").pop()?.replace(/^scx_/, "").toLowerCase();
};

export default SchedExt;
