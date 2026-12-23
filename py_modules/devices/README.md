# Custom Device Settings

## Lenovo Legion Go 2 (83N1, Ryzen Z2) — CachyOS Handheld Edition

The fork's dedicated Legion Go 2 path uses Lenovo firmware WMI attributes for the three APU power limits. It is the device-specific implementation this fork is developed and tested around.

### SPL, SPPT and FPPT

The main TDP slider controls **SPL** (sustained power). Two additional sliders configure **SPPT** and **FPPT** as offsets above SPL:

- **SPPT boost offset** sets the short-term power limit above SPL.
- **FPPT boost offset** sets the fast/peak power limit above SPL.

The UI reads Lenovo's firmware ranges and current WMI values. Each offset is bounded by the available firmware headroom and capped at 15 W. The ordering **SPL ≤ SPPT ≤ FPPT** is maintained; increasing SPL can therefore reduce the available boost offsets.

When applying a set of limits, the backend first reads all three current values. If the platform profile is already **Custom** and all three values match the requested limits, no WMI writes are issued. Otherwise it writes the three attributes and verifies the firmware read-back. If a value does not stick, the existing retry path can transition away from Custom and back before retrying.

The applied SPL/SPPT/FPPT values and firmware ranges are shown beneath the sliders. If Lenovo WMI status or its firmware ranges are unavailable, the offset controls remain unavailable rather than guessing limits.

### Auto TDP on Legion Go 2

Auto TDP is available on the Legion Go 2 path. It targets 5–144 FPS using Gamescope \`mangoapp\` CSV telemetry in Steam Game Mode and adjusts SPL while preserving the configured SPPT/FPPT offsets.

A usable RyzenAdj binary enables 0.1 W adaptive steps; without it, Auto TDP uses Lenovo WMI and the firmware-supported increment. Auto TDP falls back to the profile's fixed TDP if telemetry becomes stale and retries telemetry discovery so it can recover when fresh samples return. See the [main README](../../README.md#fps-targeted-auto-tdp) for the polling, write-rate and telemetry-log details.

The Legion Go 2 path is detected and handled separately from the legacy Legion Go / Go S WMI toggle described below. The dedicated Go 2 path does not depend on manually enabling the legacy \`Lenovo Custom TDP Mode\` advanced option.

## WMI TDP method for the Legion Go and Go S

This is the legacy upstream method for compatible Legion Go and Go S devices. When enabled, it uses Lenovo's built-in Custom TDP mode and requires compatible firmware/kernel support.

If the device exposes the option, enable **Lenovo Custom TDP Mode** in Advanced Options. The original documentation notes that a working configuration may change the power LED to purple when TDP is set through the plugin.

This legacy path is retained from upstream; the fork's device-specific validation is for the Legion Go 2 described above.

## Extra options for the ROG Ally

The upstream ROG Ally path has two extra options:

- **Enable Platform Profile Management** — helps the Ally auto-manage fans.
- **Enable TDP via Asus WMI** — enables TDP control even with Secure Boot enabled.

For finer-grained fan control, the [PowerControl Decky Plugin](https://github.com/mengmeet/PowerControl) conflicts with SimpleDeckyTDP and must not be used alongside it. A fan-curve-only fork of PowerControl is also available [here](https://github.com/aarron-lee/PowerControl); other users have reported that it works on the ROG Ally.

The ROG Ally options and other inherited device paths are documented for upstream compatibility. They are not the target of this fork's Legion Go 2-specific validation.
