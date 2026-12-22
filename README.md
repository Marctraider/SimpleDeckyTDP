# SimpleDeckyTDP

> [!CAUTION]
> **DISCLAIMER — USE AT YOUR OWN RISK.** This fork has only been modified for use with a **Lenovo Legion Go 2 running CachyOS Handheld Edition**. The fork-specific changes have not been validated on other handhelds or Linux distributions. Existing upstream functionality may remain in the code, but using this fork outside the stated target setup is unsupported. You are responsible for testing it on your device.

## Fork summary

This fork is based on [aarron-lee/SimpleDeckyTDP](https://github.com/aarron-lee/SimpleDeckyTDP). Its fork-specific work is focused on the **Lenovo Legion Go 2 (83N1, Ryzen Z2) running CachyOS Handheld Edition**.

### Legion Go 2 power control

- Adds independent **SPL, SPPT and FPPT** profile limits through Lenovo's firmware WMI interface. Firmware-declared ranges are respected, the required ordering `SPL <= SPPT <= FPPT` is maintained, and applied values are read back.
- Uses firmware-aware profile handling and retries a write through a platform-profile transition only when read-back indicates that a direct write was ignored.
- Keeps TDP settings in the default, per-game and optional AC-power profiles.

### Auto TDP

- Adds an FPS-targeted Auto TDP controller driven by **Gamescope's mangoapp CSV telemetry**. It does not depend on per-game MangoHud launch options for telemetry.
- Adjusts the profile's sustained power limit (SPL) while retaining the configured SPPT/FPPT boost offsets.
- Uses RyzenAdj's milliwatt interface for 0.1 W adaptive steps when available, with Lenovo firmware/WMI limits as the safety ceiling. Falls back to the firmware-supported step size when RyzenAdj cannot be used.
- Includes telemetry discovery, recovery/fallback handling and bounded log retention.

### MangoHud FPS limiter

- Adds a profile-aware **1–144 FPS** limiter with **Early** and **Late** methods. Settings follow the active default, per-game or AC-power profile.
- Manages only the shared MangoHud configuration entries it owns: `no_display`, `fps_limit` and `fps_limit_method`. Other user configuration lines are preserved. Disabling the limiter writes `fps_limit=0`; the key is not removed.
- Resolves the Steam user's configuration directory through Decky's user-home information when the plugin runs as root, and preserves existing file ownership and permissions.
- Writes the shared `MangoHud.conf` through an atomic file replacement, so another process cannot open a zero-length or partially written configuration during an update.
- MangoHud must already be installed and injected into a game for the in-game limiter to work. This plugin does not install or inject MangoHud. Linux MangoHud builds with the upstream config watcher can reload the changed configuration in already-running games.

### Independent profile application

- Separates profile application into **FPS, TDP/Auto TDP, GPU, CPU boost and CPU power-policy (governor/EPP)** domains.
- Individual control changes apply only their own domain. Switching profiles compares the active profiles and applies only domains whose settings changed. An FPS-only difference therefore does not rewrite TDP, GPU, CPU boost, governor or EPP settings.
- Background polling reapplies hardware-control domains without repeatedly rewriting the MangoHud configuration. An error in one domain is isolated from the others.

### CPU controls and system information

- Seeds clean-install CPU defaults with CPU boost enabled and AMD P-State EPP configured to the `powersave` governor and `balance_performance` EPP.
- Presents explicit EPP choices and adds a System Info panel showing the scaling driver, AMD P-State mode when applicable, and current CPU governor.
- Keeps System Info available independently of whether manual CPU controls are enabled.

### Resume behavior

- Removes the temporary **Max TDP on Resume** override. Resume handling reapplies the active profile rather than forcing a temporary global-maximum TDP setting.
