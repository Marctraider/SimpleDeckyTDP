# Backlog

Small follow-up items to revisit in a future build.

## Legion Go 2 boost sliders may be hidden on first load

**Status:** Implemented

**Observed:** On a fresh install / first launch, the SPPT and FPPT sliders (and the applied-limits readout) may not appear initially. They appeared after moving the main TDP slider.

**Likely cause:** The Legion Go 2 UI waits for the device name to arrive asynchronously in Redux. Lenovo WMI status and firmware ranges are fetched separately and asynchronously. The component should re-render when these requests complete, so investigate the initialization/render timing rather than requiring a TDP slider change.

**Implemented:**
- Render the Go 2 boost controls immediately without waiting for asynchronous device-name detection.
- Show a waiting/unavailable state while Lenovo WMI status and firmware ranges are loading.
- Keep the sliders disabled until all firmware ranges and read-back values are available.
- Hardware verification on a fresh install and after a plugin restart remains pending.

**Scope:** UI initialization only. Existing SPL/SPPT/FPPT writes, firmware read-back verification, polling, and resume behaviour are unchanged.
