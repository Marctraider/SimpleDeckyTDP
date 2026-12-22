import { useDispatch, useSelector } from "react-redux";
import {
  activeTdpProfileSelector,
  setFpsLimit,
  setFpsLimitEnabled,
  setFpsLimitMethod,
} from "../../redux-modules/settingsSlice";
import {
  DeckyRow,
  DeckySection,
  DeckySlider,
  DeckyToggle,
  NotchLabel,
} from "../atoms/DeckyFrontendLib";
import t from "../../i18n/i18n";

const methodLabels: NotchLabel[] = [
  { notchIndex: 0, label: "Early (Frame pacing)", value: 0 },
  { notchIndex: 1, label: "Late (Low latency)", value: 1 },
];

const MangoHudFpsLimiter = () => {
  const dispatch = useDispatch();
  const { tdpProfile } = useSelector(activeTdpProfileSelector);

  const enabled = Boolean(tdpProfile?.fpsLimitEnabled ?? false);
  const fpsLimit = Number(tdpProfile?.fpsLimit ?? 60);
  const method = tdpProfile?.fpsLimitMethod === "early" ? "early" : "late";
  const autoTdpEnabled = Boolean(tdpProfile?.autoTdpEnabled ?? false);
  const autoTdpTargetFps = Number(tdpProfile?.autoTdpTargetFps ?? 60);
  const recommendedMinimumFpsLimit = Math.ceil(autoTdpTargetFps * 1.1);
  const showAutoTdpHeadroomWarning =
    enabled && autoTdpEnabled && fpsLimit < recommendedMinimumFpsLimit;

  return (
    <DeckySection title={t("MANGOHUD_FPS_LIMIT_TITLE", "MangoHud FPS Limiter")}>
      <DeckyRow>
        <div
          style={{
            width: "100%",
            color: "#e5a84b",
            fontSize: "12px",
            lineHeight: 1.4,
            padding: "4px 12px",
          }}
        >
          Warning: Switching between profiles with different FPS limiter settings
          (enabled state, FPS limit, or method) rewrites MangoHud.conf and triggers
          a live MangoHud reload. This may crash some running games, including
          when switching between AC and battery profiles. Keep these settings
          identical across profiles, or switch profiles only while the game is closed.
        </div>
      </DeckyRow>
      <DeckyRow>
        <DeckyToggle
          label={t("MANGOHUD_FPS_LIMIT_ENABLE", "Enable FPS limiter")}
          checked={enabled}
          onChange={(value: boolean) => dispatch(setFpsLimitEnabled(value))}
          description={t(
            "MANGOHUD_FPS_LIMIT_DESCRIPTION",
            'MANGOHUD=1 and MANGOHUD_CONFIGFILE=/home/username/.config/MangoHud/MangoHud.conf must be included in the game launch environment. Replace username with the name of your Steam user home directory.',
          )}
          highlightOnFocus
        />
      </DeckyRow>
      {enabled && (
        <>
          <DeckyRow>
            <DeckySlider
              label={t("MANGOHUD_FPS_LIMIT_VALUE", "FPS limit")}
              value={fpsLimit}
              min={1}
              max={144}
              step={1}
              valueSuffix=" FPS"
              showValue
              validValues="range"
              bottomSeparator="none"
              onChange={(value: number) => dispatch(setFpsLimit(value))}
            />
          </DeckyRow>
          {showAutoTdpHeadroomWarning && (
            <DeckyRow>
              <div
                style={{
                  width: "100%",
                  color: "#e5484d",
                  fontSize: "12px",
                  lineHeight: 1.4,
                  padding: "4px 12px",
                }}
              >
                {recommendedMinimumFpsLimit <= 144
                  ? `Auto TDP targets ${autoTdpTargetFps} FPS. For at least 10% headroom, set the FPS limit to ${recommendedMinimumFpsLimit} FPS or higher. The current ${fpsLimit} FPS limit can hide available performance from Auto TDP.`
                  : `Auto TDP targets ${autoTdpTargetFps} FPS. The 144 FPS limiter ceiling cannot provide the recommended 10% headroom; consider lowering the Auto TDP target or disabling the FPS limiter.`}
              </div>
            </DeckyRow>
          )}
          <DeckyRow>
            <DeckySlider
              label={t("MANGOHUD_FPS_LIMIT_METHOD", "Limiter method")}
              value={method === "early" ? 0 : 1}
              min={0}
              max={1}
              step={1}
              notchCount={2}
              notchLabels={methodLabels}
              notchTicksVisible
              showValue={false}
              bottomSeparator="none"
              onChange={(value: number) =>
                dispatch(setFpsLimitMethod(value === 0 ? "early" : "late"))
              }
            />
          </DeckyRow>
        </>
      )}
    </DeckySection>
  );
};

export default MangoHudFpsLimiter;
