import { useDispatch, useSelector } from "react-redux";
import {
  activeTdpProfileSelector,
  setAutoTdpEnabled,
  setAutoTdpTargetFps,
} from "../../redux-modules/settingsSlice";
import {
  DeckyRow,
  DeckySection,
  DeckySlider,
  DeckyToggle,
} from "../atoms/DeckyFrontendLib";
import t from "../../i18n/i18n";

const AutoTdp = () => {
  const dispatch = useDispatch();
  const { tdpProfile } = useSelector(activeTdpProfileSelector);

  const enabled = Boolean(tdpProfile?.autoTdpEnabled ?? false);
  const targetFps = Number(tdpProfile?.autoTdpTargetFps ?? 60);

  return (
    <DeckySection title={t("AUTO_TDP_TITLE", "Auto TDP")}>
      <DeckyRow>
        <DeckyToggle
          label={t("AUTO_TDP_ENABLE", "Enable Auto TDP")}
          checked={enabled}
          onChange={(value: boolean) => dispatch(setAutoTdpEnabled(value))}
          description={t(
            "AUTO_TDP_DESCRIPTION",
            "Automatically adjusts sustained TDP to maintain the target FPS. Requires MangoHud enabled for the game in its launch options.",
          )}
          highlightOnFocus
        />
      </DeckyRow>
      {enabled && (
        <DeckyRow>
          <DeckySlider
            label={t("AUTO_TDP_TARGET_FPS", "Target FPS")}
            value={targetFps}
            min={1}
            max={144}
            step={1}
            valueSuffix=" FPS"
            showValue
            validValues="range"
            bottomSeparator="none"
            onChange={(value: number) => dispatch(setAutoTdpTargetFps(value))}
          />
        </DeckyRow>
      )}
    </DeckySection>
  );
};

export default AutoTdp;
