# Backlog

Small follow-up items to revisit in a future build.

## Legion Go 2 boost sliders may be hidden on first load

**Status:** Not implemented · Low priority

**Observed:** On a fresh install / first launch, the SPPT and FPPT sliders (and the applied-limits readout) may not appear initially. They appeared after moving the main TDP slider.

**Likely cause:** The Legion Go 2 UI waits for the device name to arrive asynchronously in Redux. Lenovo WMI status and firmware ranges are fetched separately and asynchronously. The component should re-render when these requests complete, so investigate the initialization/render timing rather than requiring a TDP slider change.

**Follow-up for the next build:**
- Make the Legion Go 2 controls appear as soon as device identification is available.
- Show a clear waiting state while Lenovo WMI status/ranges are being fetched.
- Keep the sliders disabled until firmware ranges and read-back values are available.
- Verify on a fresh install and after a plugin restart.

**Scope:** UI initialization only. Preserve the existing SPL/SPPT/FPPT write, firmware read-back verification, polling, and resume behaviour. Do not implement until this item is deliberately picked up for a future build.
