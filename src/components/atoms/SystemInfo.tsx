import { useEffect, useState } from "react";
import { getCurrentPowerGovernor } from "../../backend/utils";
import { PowerControlInfo } from "../../utils/constants";
import { DeckyRow, DeckySection } from "./DeckyFrontendLib";
import t from "../../i18n/i18n";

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
  const { scalingDriver, pstateStatus } = powerControlInfo;
  const [currentGovernor, setCurrentGovernor] = useState<string | null | undefined>(
    undefined,
  );

  // Read the live governor once when the System Info panel mounts.
  // It is intentionally not polled; the panel is a startup snapshot.
  useEffect(() => {
    let disposed = false;

    const refreshGovernor = async () => {
      try {
        const governor = await getCurrentPowerGovernor();
        if (!disposed) {
          setCurrentGovernor(governor ?? null);
        }
      } catch {
        if (!disposed) {
          setCurrentGovernor(null);
        }
      }
    };

    void refreshGovernor();

    return () => {
      disposed = true;
    };
  }, []);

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

  const driverLabel = scalingDriver
    ? SCALING_DRIVER_LABELS[scalingDriver] ?? formatTitleCase(scalingDriver)
    : unavailable;

  return (
    <DeckySection title={t("CPU_SYSTEM_INFO_TITLE", "System Info")}>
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
        label={t("CPU_SYSTEM_INFO_GOVERNOR", "Governor")}
        value={governorLabel}
      />
    </DeckySection>
  );
};

export default SystemInfo;
