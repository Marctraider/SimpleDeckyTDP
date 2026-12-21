import { useTdpRange } from "../../hooks/useTdpRange";
import { useSetTdp } from "../../hooks/useTdpProfiles";
import { useSelector } from "react-redux";
import { getCurrentTdpInfoSelector } from "../../redux-modules/settingsSlice";
import ErrorBoundary from "../ErrorBoundary";
import { DeckyRow, DeckySlider } from "../atoms/DeckyFrontendLib";
import t from '../../i18n/i18n';
import LegionGo2TdpOffsets from "./LegionGo2TdpOffsets";

export const TdpSlider = ({ disabled = false }: { disabled?: boolean }) => {
  const [minTdp, maxTdp] = useTdpRange();
  const setTdp = useSetTdp();
  const { tdp } = useSelector(getCurrentTdpInfoSelector);
  const displayedTdp = Math.max(
    minTdp,
    Math.min(maxTdp, Number(tdp ?? minTdp)),
  );

  return (
    <>
      <DeckyRow>
        <ErrorBoundary title="TDP Slider">
          <DeckySlider
            value={displayedTdp}
            label={t('TDP_SLIDER_LABEL', 'TDP (Watts)')}
            min={minTdp}
            max={maxTdp}
            step={1}
            disabled={disabled}
            onChange={(newTdp) => setTdp(newTdp)}
            notchTicksVisible
            showValue
          />
        </ErrorBoundary>
      </DeckyRow>
      <LegionGo2TdpOffsets disabled={disabled} />
    </>
  );
};
