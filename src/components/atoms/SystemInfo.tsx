import { useEffect, useState } from "react";
import {
  getCurrentEpp,
  getCurrentPowerGovernor,
} from "../../backend/utils";
import { PowerControlInfo, simpleEppLabels } from "../../utils/constants";
import { DeckyRow, DeckySection } from "./DeckyFrontendLib";
import t from "../../i18n/i18n";

const INFO_POLL_INTERVAL_MS = 2000;

const SCALING_DRIVER_LABELS: Record<string, string> = {
  "amd-pstate-epp": "AMD P-State EPP",
  "amd-pstate": "AMD P-State",
  intel_pstate: "Intel P-State",
  intel_cpufreq: "Intel CPUFreq",
  "acpi-cpufreq": "ACPI CPUFreq",
};

const PSTATE_DRIVERS = new Set([
  "amd-pstate-epp",
  "amd-pstate",
  "intel_pstate",
]);

const formatTitleCase = (value: string) =>
  value.replace(/[-_]/g, " ").replace(/\b\w/g, (letter) => letter.toUpperCase());

const InfoRow = ({ label, value }: { label: string; value: string }) => (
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
      <span>{label}</span>
      <strong style={{ textAlign: "right" }}>{value}</strong>
    </div>
  </DeckyRow>
);

const SystemInfo = ({
  powerControlInfo,
}: {
  powerControlInfo: PowerControlInfo;
}) => {
  const { deviceName, scalingDriver, pstateStatus } = powerControlInfo;
  const supportsEpp = Boolean(
    powerControlInfo.supportsEpp || powerControlInfo.eppOptions?.length,
  );
  const [currentGovernor, setCurrentGovernor] = useState<string | null | undefined>(
    undefined,
  );
  const [currentEpp, setCurrentEpp] = useState<string | null | undefined>(
    undefined,
  );

  useEffect(() => {
    let disposed = false;
    let requestInFlight = false;

    const refreshCpuPolicy = async () => {
      if (requestInFlight || !scalingDriver) return;
      requestInFlight = true;

      try {
        const [governor, epp] = await Promise.all([
          getCurrentPowerGovernor(),
          supportsEpp ? getCurrentEpp() : Promise.resolve(null),
        ]);

        if (!disposed) {
          setCurrentGovernor(governor ?? null);
          setCurrentEpp(epp ?? null);
        }
      } catch {
        if (!disposed) {
          setCurrentGovernor(null);
          setCurrentEpp(null);
        }
      } finally {
        requestInFlight = false;
      }
    };

    setCurrentGovernor(undefined);
    setCurrentEpp(supportsEpp ? undefined : null);
    void refreshCpuPolicy();

    const intervalId = window.setInterval(() => {
      void refreshCpuPolicy();
    }, INFO_POLL_INTERVAL_MS);

    return () => {
      disposed = true;
      window.clearInterval(intervalId);
    };
  }, [scalingDriver, supportsEpp]);

  if (!deviceName && !scalingDriver) {
    return null;
  }

  const unavailable = t("CPU_SYSTEM_INFO_UNAVAILABLE", "Unavailable");
  const reading = t("CPU_SYSTEM_INFO_READING", "Reading...");
  const governorLabel =
    currentGovernor === undefined
      ? reading
      : currentGovernor === null
        ? unavailable
        : currentGovernor === "mixed"
          ? t("CPU_SYSTEM_INFO_MIXED", "Mixed across CPU cores")
          : formatTitleCase(currentGovernor);

  const eppLabel =
    currentEpp === undefined
      ? reading
      : currentEpp === null
        ? unavailable
        : currentEpp === "mixed"
          ? t("CPU_SYSTEM_INFO_MIXED", "Mixed across CPU cores")
          : simpleEppLabels[currentEpp] ?? formatTitleCase(currentEpp);

  const driverLabel = scalingDriver
    ? SCALING_DRIVER_LABELS[scalingDriver] ?? formatTitleCase(scalingDriver)
    : unavailable;

  return (
    <DeckySection title={t("CPU_SYSTEM_INFO_TITLE", "System Info")}>
      {deviceName && (
        <InfoRow
          label={t("CPU_SYSTEM_INFO_DEVICE", "Device")}
          value={deviceName}
        />
      )}
      <InfoRow
        label={t("CPU_SYSTEM_INFO_DRIVER", "Scaling driver")}
        value={driverLabel}
      />
      {PSTATE_DRIVERS.has(scalingDriver) && (
        <InfoRow
          label={t("CPU_SYSTEM_INFO_PSTATE_MODE", "P-State mode")}
          value={pstateStatus ? formatTitleCase(pstateStatus) : unavailable}
        />
      )}
      <InfoRow
        label={t("CPU_SYSTEM_INFO_GOVERNOR", "Current governor")}
        value={governorLabel}
      />
      {supportsEpp && (
        <InfoRow
          label={t("CPU_EPP_CURRENT_LABEL", "Current EPP")}
          value={eppLabel}
        />
      )}
    </DeckySection>
  );
};

export default SystemInfo;
