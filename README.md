# SimpleDeckyTDP — Legion Go 2 fork

> [!CAUTION]
> **USE AT YOUR OWN RISK.** This fork's device-specific changes are developed for a **Lenovo Legion Go 2 (83N1, Ryzen Z2) running CachyOS Handheld Edition**. They have not been validated on other handhelds or Linux distributions. The repository retains much of upstream SimpleDeckyTDP, but that does not mean the fork-specific behavior is supported on every upstream device. Test on your own hardware and keep a way to recover from failed power-control changes.

This fork is based on [aarron-lee/SimpleDeckyTDP](https://github.com/aarron-lee/SimpleDeckyTDP). The sections below describe the **net, currently retained changes relative to the upstream baseline**, rather than a chronological list of commits. Intermediate experiments and changes later reverted are intentionally not described as current features.

## Fork-specific functionality

### Lenovo Legion Go 2 power limits

The Legion Go 2 backend controls Lenovo's three firmware power attributes independently:

- **SPL** — sustained power limit, controlled by the main TDP slider.
- **SPPT** — short-term boost limit, configured as an offset above SPL.
- **FPPT** — fast/peak boost limit, also configured as an offset above SPL.

The profile stores SPL plus the SPPT and FPPT offsets. The UI shows the firmware read-back values and available ranges. Offsets are bounded by the firmware-declared per-attribute ranges, capped at 15 W, and constrained so that **SPL ≤ SPPT ≤ FPPT**.

The WMI write path reads all three current values before writing. When Lenovo's **Custom** platform profile is already active and all three values match, it skips the writes. When they do not match, it retains the write/read-back verification and retry path, including a platform-profile transition if the firmware ignores an in-place write.

### FPS-targeted Auto TDP

Auto TDP is implemented for the Legion Go 2 and is saved as part of the active Decky TDP profile (default, per-game, and AC-power profiles where enabled).

- Auto TDP is **off by default**, with a default target of **60 FPS**. When enabled, set a target from **5 to 144 FPS**. The controller adjusts **SPL** to approach that target while preserving the profile's SPPT and FPPT boost offsets.
- FPS samples come from **Gamescope's `mangoapp` CSV telemetry in Steam Game Mode**. The plugin configures the live `mangoapp` logging block itself; Auto TDP does **not** require a per-game `MANGOHUD=1` launch option.
- The controller consumes the CSV's **FPS column only**. Frametime is not parsed or used as a control input.
- Telemetry is sampled at approximately **115 ms**. Actual TDP writes are rate-limited to a minimum interval of **1.01 seconds** to avoid rapid firmware/EC writes.
- When a usable RyzenAdj binary is available, live limits can use **0.1 W (100 mW) steps**. Otherwise Auto TDP remains functional through Lenovo WMI, using the firmware-supported step size. The status display reports the active backend and step size.
- If telemetry is missing or becomes stale, Auto TDP falls back to the profile's fixed TDP and periodically retries telemetry discovery. It can resume automatically when fresh FPS samples return.
- Generated CSV logs are bounded to **14 days, 256 MB total, and 80 files**; the file currently being written is retained.

Auto TDP is an FPS-to-power controller. It does not read frametime, detect shader compilation or asset-streaming stutter, or directly control CPU/GPU clocks.

#### Why Auto TDP can still matter on Linux

Linux does not automatically avoid every power-efficiency problem caused by an FPS cap. The behavior depends on how a game schedules its logic relative to frame generation. In games where most game logic is tightly bound to generated frames, lowering the frame rate also reduces the amount of game logic that needs to be processed. Those games generally do not replace the GPU power freed by the cap with the same amount of CPU work.

Other games do not bind all of their game logic to the generated frame rate. **Cyberpunk 2077 in testing with CPU Boost enabled** is an example of this behavior: even when an FPS cap reduces the number of frames rendered and lowers GPU load, some game logic continues to run at its usual processing rate. The CPU can therefore take up the APU power budget freed by the GPU, with CPU-bound work causing a single core to boost toward its maximum frequency. That extra CPU power draw can consume the savings from the FPS cap, leaving the capped game using as much or even more total power than it did without the cap.

This behavior has been observed on both Windows and Linux; Linux alone does not prevent it. In the Cyberpunk case, changing CPU schedulers, governors or EPP settings did not resolve the behavior. Disabling CPU Boost stopped it, but that is a blunt workaround: it also prevents games from using boost clocks when they would otherwise be beneficial. Auto TDP provides a more flexible way to manage the APU's sustained power budget while retaining CPU Boost, and remains useful for games that exhibit this behavior.

### Profile-aware MangoHud FPS limiter

The fork adds a **1–144 FPS** MangoHud limiter with separate **Early (Frame pacing)** and **Late (Low latency)** methods. The setting is stored per Decky TDP profile, so it can differ between the default, game and optional AC-power profiles. New AC profiles start with the limiter disabled.

For the in-game limiter, MangoHud must already be installed/injected, and the game launch environment must point to the same shared configuration file, for example:

```bash
MANGOHUD=1 MANGOHUD_CONFIGFILE="$HOME/.config/MangoHud/MangoHud.conf" %command%
```

The plugin resolves the Steam user's home directory when Decky runs as root; it does not silently write to `/root/.config`. It manages only its marked MangoHud settings: `no_display`, `fps_limit` and `fps_limit_method`. The overlay is hidden for limiter-only use, and disabling the cap writes `fps_limit=0`. Other user MangoHud directives are preserved.

MangoHud config changes are written using an atomic file replacement, preserve the existing file's ownership and permissions, and are skipped when the generated content is unchanged. **Profile changes that alter the limiter settings rewrite `MangoHud.conf` and trigger a live MangoHud reload. Some running games may crash during that reload, including on an AC/battery profile switch.** Keep limiter settings identical between profiles, or change profiles while the game is closed.

When Auto TDP is enabled, the UI warns if the FPS cap is below the recommended **10% headroom** above the Auto TDP target; a cap that is too close to the target can hide performance that Auto TDP could otherwise use.

### AC/DC sched-ext scheduler profiles

The fork adds a **sched-ext Scheduler** section backed by CachyOS **`scx_loader`**:

- Save a scheduler and supported mode independently for **Battery / DC** and **Plugged in / AC**.
- These scheduler choices are global for the power source; they are shared by all game profiles and are not per-game settings.
- Select the system default or a scheduler/mode reported by `scx_loader`. Available modes depend on the selected scheduler.
- The plugin applies the corresponding choice when the detected power source changes. The UI reports both loader state and the scheduler state exposed by the kernel.
- Choosing **System default** restores the default configured in `scx_loader`. The plugin does not edit `/etc/scx_loader.toml`; authorization, when required, is handled by the system's PolicyKit agent.

This section requires a working `scx_loader` D-Bus service and sched-ext support in the running kernel. It is not a generic scheduler manager for systems without `scx_loader`.

### CPU controls and System Info

- Clean default TDP profiles store **CPU Boost enabled**.
- The recommended CPU power profile uses the `powersave` governor. For `amd-pstate-epp`, its recommended EPP is `balance_performance`; the equivalent Intel P-State default is `balance_power`.
- The CPU controls expose CPU Boost and the EPP selector. The fork no longer exposes the upstream manual CPU governor slider; the active governor is reported in **System Info** instead.
- **Current EPP** is shown separately and refreshed periodically, including a mixed-core indication when values differ between cores.
- **System Info** reports the detected scaling driver, AMD/Intel P-State mode where applicable, and current CPU governor.

### Profile application and background work

Profile application is split into independent domains: **FPS, TDP/Auto TDP, GPU, CPU Boost, and CPU power policy**.

- Editing one control applies only its own domain.
- Switching profiles compares the active profiles and applies only domains whose settings changed. An FPS-only difference does not rewrite TDP, GPU or CPU settings.
- A failure in one domain is logged without preventing the other domains from being applied.
- Background polling reasserts **TDP only**. It does not repeatedly rewrite MangoHud configuration or reapply GPU and CPU settings.

### Resume and settings reset

Resume handling reapplies the active Steam profile after the system controls have resumed, with a second delayed pass for firmware values that settle later. It does not use a temporary global-maximum TDP override. If Auto TDP is enabled, its resume path re-establishes the profile ceiling and reacquires telemetry.

The **Reset Settings** action performs a broader cleanup than deleting the settings JSON alone:

- Stops Auto TDP and removes its generated telemetry block and CSV logs.
- Removes the plugin-owned FPS limiter block from the shared MangoHud config while preserving unrelated user directives.
- Requests restoration of the `scx_loader` system-default scheduler; failures are reported as reset warnings.
- Resets a supported device charge limit to 100%.
- Deletes the plugin's saved settings/profile directory and restarts Decky Loader.

## Scope differences from upstream

Some upstream controls are intentionally not exposed by this fork:

- SMT controls and the AMD undervolting UI were removed.
- The manual CPU governor slider was removed; governor information remains visible in System Info.
- The temporary **Max TDP on Resume** option and behavior were removed. Resume reapplies the active profile instead.

The original upstream project supports additional devices and configurations. Those inherited code paths are not a claim that the fork's Legion Go 2 changes have been tested on those devices.

For the Lenovo-specific Custom TDP details and the distinction between the Legion Go 2 path and the legacy Legion Go / Go S WMI option, see [Custom Device Settings](py_modules/devices/README.md).

## Development checks

The fork adds regression coverage for Auto TDP, Lenovo WMI TDP writes, MangoHud configuration/telemetry cleanup, sched-ext integration, and settings reset. The GitHub Actions build checks Python syntax, runs the Python regression suite, builds the frontend, and packages the Decky plugin.
