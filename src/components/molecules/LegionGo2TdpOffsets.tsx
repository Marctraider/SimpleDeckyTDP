import { useEffect, useState } from "react";
import { useDispatch, useSelector } from "react-redux";
import { DeckyRow, DeckySlider } from "../atoms/DeckyFrontendLib";
import { getLenovoTdpStatus, LenovoTdpStatus } from "../../backend/utils";
import {
  activeTdpProfileSelector,
  setReduxFpptOffset,
  setReduxSpptOffset,
} from "../../redux-modules/settingsSlice";
import { useTdpRange } from "../../hooks/useTdpRange";

const MAX_BOOST_OFFSET_W = 15;

const emptyStatus: LenovoTdpStatus = {
  available: false,
  values: { spl: null, sppt: null, fppt: null },
  minimum: { spl: null, sppt: null, fppt: null },
  maximum: { spl: null, sppt: null, fppt: null },
  profile: null,
};

const LegionGo2TdpOffsets = ({ disabled = false }: { disabled?: boolean }) => {
  const dispatch = useDispatch();
  const { tdpProfile } = useSelector(activeTdpProfileSelector);
  const [minTdp, maxTdp] = useTdpRange();
  const tdp = Math.max(
    minTdp,
    Math.min(maxTdp, Number(tdpProfile?.tdp ?? 12)),
  );
  const spptOffset = tdpProfile?.spptOffset ?? 0;
  const fpptOffset = tdpProfile?.fpptOffset ?? 0;
  const [status, setStatus] = useState<LenovoTdpStatus | null>(null);

  const statusReady = Boolean(
    status?.available &&
    status.minimum.spl != null &&
    status.minimum.sppt != null &&
    status.minimum.fppt != null &&
    status.maximum.spl != null &&
    status.maximum.sppt != null &&
    status.maximum.fppt != null &&
    status.values.spl != null &&
    status.values.sppt != null &&
    status.values.fppt != null
  );

  useEffect(() => {
    let active = true;

    const refresh = async () => {
      try {
        const next = await getLenovoTdpStatus();
        if (active) setStatus(next);
      } catch {
        if (active) setStatus(emptyStatus);
      }
    };

    void refresh();
    const intervalId = window.setInterval(() => void refresh(), 2000);
    return () => {
      active = false;
      window.clearInterval(intervalId);
    };
  }, []);

  const firmwareSpptHeadroom =
    status?.maximum.sppt == null ? 0 : Math.max(0, status.maximum.sppt - tdp);
  const firmwareFpptHeadroom =
    status?.maximum.fppt == null ? 0 : Math.max(0, status.maximum.fppt - tdp);

  // Limit each offset to 15 W, as in LegionGo2Companion, and never allow
  // SPPT to exceed the available FPPT headroom.
  const fpptMax = Math.min(MAX_BOOST_OFFSET_W, firmwareFpptHeadroom);
  const spptMax = Math.min(MAX_BOOST_OFFSET_W, firmwareSpptHeadroom, fpptMax);
  const shownSpptOffset = Math.min(spptOffset, spptMax);
  const shownFpptOffset = Math.min(Math.max(fpptOffset, shownSpptOffset), fpptMax);

  // If raising SPL removes available boost headroom, persist the bounded offsets
  // so the sliders, saved profile and firmware target continue to agree.
  useEffect(() => {
    if (!statusReady) return;

    if (shownSpptOffset !== spptOffset) {
      dispatch(setReduxSpptOffset(shownSpptOffset));
    }
    if (shownFpptOffset !== fpptOffset) {
      dispatch(setReduxFpptOffset(shownFpptOffset));
    }
  }, [
    dispatch,
    statusReady,
    tdp,
    spptOffset,
    fpptOffset,
    shownSpptOffset,
    shownFpptOffset,
  ]);

  const values = status?.values;
  const appliedText = statusReady
    ? `SPL ${values?.spl} W  ·  SPPT ${values?.sppt} W  ·  FPPT ${values?.fppt} W`
    : status === null
      ? "Waiting for Lenovo WMI status and firmware ranges…"
      : "Lenovo WMI ranges/read-back are not currently available";

  const onSpptChange = (value: number) => {
    dispatch(setReduxSpptOffset(value));
    if (fpptOffset < value) dispatch(setReduxFpptOffset(value));
  };

  const onFpptChange = (value: number) => {
    dispatch(setReduxFpptOffset(value));
    if (spptOffset > value) dispatch(setReduxSpptOffset(value));
  };

  return (
    <>
      <DeckyRow>
        <DeckySlider
          label={`SPPT boost offset · +${shownSpptOffset} W`}
          value={shownSpptOffset}
          min={0}
          max={Math.max(1, spptMax)}
          step={1}
          disabled={disabled || !statusReady || spptMax === 0}
          onChange={onSpptChange}
          notchTicksVisible
          showValue
        />
      </DeckyRow>
      <DeckyRow>
        <DeckySlider
          label={`FPPT boost offset · +${shownFpptOffset} W`}
          value={shownFpptOffset}
          min={shownSpptOffset}
          max={Math.max(1, fpptMax)}
          step={1}
          disabled={disabled || !statusReady || fpptMax <= shownSpptOffset}
          onChange={onFpptChange}
          notchTicksVisible
          showValue
        />
      </DeckyRow>
      <DeckyRow>
        <div style={{ width: "100%", padding: "4px 12px", fontSize: "12px" }}>
          <div style={{ fontWeight: 600, marginBottom: "4px" }}>Applied limits</div>
          <div>{appliedText}</div>
          <div style={{ opacity: 0.65, marginTop: "3px" }}>
            Source: Lenovo WMI{status?.profile ? ` · ${status.profile} profile` : ""}
          </div>
        </div>
      </DeckyRow>
    </>
  );
};

export default LegionGo2TdpOffsets;
