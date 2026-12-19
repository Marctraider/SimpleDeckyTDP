import { useDispatch, useSelector } from "react-redux";
import {
  getPowerControlInfoSelector,
  updateEpp,
} from "../../redux-modules/settingsSlice";
import {
  DEFAULT_POWER_CONTROLS,
  EppOptions,
  PowerControlInfo,
  ScalingDrivers,
  simpleEppLabels,
} from "../../utils/constants";
import { FC } from "react";
import { DeckySlider, NotchLabel } from "./DeckyFrontendLib";
import t from '../../i18n/i18n';

const getOptions = (eppOptions: string[]) => {
  const idxToOption: { [key: number]: string } = {};
  const optionToIdx: { [key: string]: number } = {};
  const notchLabels: NotchLabel[] = [];

  let notchIdx = 0;
  eppOptions.forEach((option) => {
    if (EppOptions[option]) {
      idxToOption[notchIdx] = option;
      optionToIdx[option] = notchIdx;

      const label = simpleEppLabels[option] ?? option.replace(/_/g, " ");

      notchLabels.push({
        notchIndex: notchIdx,
        label,
        value: notchIdx,
      });
      notchIdx++;
    }
  });

  return { idxToOption, optionToIdx, notchLabels };
};

const EppSlider: FC<{ powerControlInfo: PowerControlInfo }> = ({
  powerControlInfo,
}) => {
  const { eppOptions, pstateStatus, scalingDriver } = powerControlInfo;
  const { powerGovernor, epp } = useSelector(
    getPowerControlInfoSelector(scalingDriver)
  );
  const dispatch = useDispatch();

  if (!eppOptions || eppOptions?.length == 0) {
    return null;
  }

  const { idxToOption, optionToIdx, notchLabels } = getOptions(eppOptions);

  let handleSliderChange = (value: number) => {
    if (powerGovernor === "performance" && pstateStatus === "active") {
      return;
    }
    const eppOption = idxToOption[value];
    return dispatch(updateEpp({ epp: eppOption, scalingDriver }));
  };

  const defaultEpp = DEFAULT_POWER_CONTROLS[scalingDriver]?.epp || "power";

  let sliderValue = optionToIdx[epp || defaultEpp];

  if (
    powerGovernor === "performance" &&
    pstateStatus === "active" &&
    (scalingDriver === ScalingDrivers.PSTATE_EPP ||
      scalingDriver == ScalingDrivers.INTEL_PSTATE)
  ) {
    // return (
    //   <Field disabled>
    //     EPP cannot be changed while Governor is set to Performance
    //   </Field>
    // );
    return null;
  }

  return (
    <>
    <DeckySlider
      label={t("CPU_EPP_LABEL", "Energy Performance Preference")}
      value={sliderValue}
      min={0}
      max={notchLabels.length - 1}
      step={1}
      notchCount={notchLabels.length}
      // The labels are rendered once below at the smaller custom font size.
      // An explicit empty list prevents SliderField from drawing a second set.
      notchLabels={[]}
      notchTicksVisible
      showValue={false}
      bottomSeparator={"none"}
      onChange={handleSliderChange}
    />
    <div
      style={{
        position: "relative",
        height: "14px",
        margin: "-4px 12px 0",
        overflow: "visible",
      }}
    >
      {notchLabels.map(({ notchIndex, label }) => {
        const lastIndex = notchLabels.length - 1;
        const left = lastIndex > 0 ? (notchIndex / lastIndex) * 100 : 50;
        const translateX =
          notchIndex === 0
            ? "translateX(0)"
            : notchIndex === lastIndex
              ? "translateX(-100%)"
              : "translateX(-50%)";

        return (
          <span
            key={notchIndex}
            style={{
              position: "absolute",
              left: `${left}%`,
              transform: translateX,
              fontSize: "11px",
              lineHeight: "12px",
              whiteSpace: "nowrap",
            }}
          >
            {label}
          </span>
        );
      })}
    </div>
    </>
  );
};

export default EppSlider;
