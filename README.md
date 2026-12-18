# SimpleDeckyTDP

> [!CAUTION]
> **DISCLAIMER — USE AT YOUR OWN RISK.** This fork has only been modified for use with a **Lenovo Legion Go 2 running CachyOS Handheld Edition**. The fork-specific changes have not been validated on other handhelds or Linux distributions. Existing upstream functionality may remain in the code, but using this fork outside the stated target setup is unsupported. You are responsible for testing it on your device.

[![](https://img.shields.io/github/downloads/Marctraider/SimpleDeckyTDP/total.svg)](https://github.com/Marctraider/SimpleDeckyTDP/releases)

A Linux TDP Decky plugin based on [aarron-lee/SimpleDeckyTDP](https://github.com/aarron-lee/SimpleDeckyTDP), with fork-specific changes focused on the Lenovo Legion Go 2 running CachyOS Handheld Edition. The inherited project includes AMD support and experimental Intel support.

## What's different from the original?

This fork retains the existing SimpleDeckyTDP feature set while adding and adjusting functionality for the **Lenovo Legion Go 2 on CachyOS Handheld Edition**.

### Legion Go 2 power-limit controls

- **Independent SPL, SPPT and FPPT limits:** The main TDP slider controls SPL. Separate boost-offset controls set SPPT and FPPT independently.
- **Lenovo firmware interface:** Legion Go 2 power-limit writes use Lenovo's firmware WMI attributes instead of routing this device through RyzenAdj.
- **Firmware-range validation:** Each limit is clamped to its firmware-declared range while preserving the required order: `SPL <= SPPT <= FPPT`.
- **Read-back verification:** After a write, the plugin reads the values back from firmware and reports the applied SPL, SPPT and FPPT values, along with the active platform profile. These are configured limits, not live power-consumption readings.
- **Conditional firmware retry:** The plugin first attempts a direct write in the Custom platform profile. It only switches temporarily to another available platform profile and back to Custom when firmware read-back indicates that a direct write was ignored.
- **Profile persistence:** SPL, SPPT and FPPT settings are retained in the existing default, per-game and optional AC-power TDP profiles. The normal profile polling and resume handling reapply the active values.

### Legion Go 2 CPU controls and defaults

- Clean-install defaults initialize CPU boost and SMT as enabled, with the AMD P-State EPP configuration seeded to the `powersave` governor and `balance_performance` EPP.
- The CPU governor slider and obsolete simple-EPP toggle were removed from the UI. The EPP slider presents explicit notch labels such as **Power Saving**, **Balanced -- Saving**, **Balanced -- Performance** and **Performance**.
- CPU boost controls are shown while the Legion Go 2 firmware interface is initializing, rather than waiting for that initialization before displaying the controls.

### MangoHud FPS limiter

- The FPS limiter can be enabled or disabled per active TDP profile, with a target from **1 to 144 FPS** and MangoHud's **Early** or **Late** limiter method.
- The method labels explain the trade-off: **Early (Frame pacing)** and **Late (Low latency)**.
- FPS settings are stored with default, per-game and optional AC/DC profiles. A newly created AC profile starts with the FPS limiter disabled.
- When the active profile changes, the plugin updates the shared MangoHud configuration. It ensures `no_display` is present so MangoHud remains injected for FPS limiting without showing its HUD. Disabling the limiter writes `fps_limit=0`; unrelated MangoHud options are preserved.
- On CachyOS Handheld, the plugin resolves the Steam user's home directory through Decky's `DECKY_USER_HOME`, rather than accidentally writing the configuration under `/root` when the Decky plugin process runs as root. Newly created configuration directories and files are assigned usable ownership and permissions for the handheld user.
- The plugin manages the `no_display`, `fps_limit` and `fps_limit_method` entries. `no_display` hides MangoHud's HUD by default while leaving its rendering layer active for FPS limiting. MangoHud must already be installed and injected into the game process. Injection can be configured per game or globally by the system; this plugin does not install MangoHud, enable global injection, draw an overlay, or control Gamescope's own FPS limiter.




- [What's different from the original?](#whats-different-from-the-original)
- [Features](#features)
- [Compatibility](#compatibility)
- [Requirements](#requirements)
- [Installation](#install)
  - [Prerequisites](#prerequisites)
  - [Quick Install / Update](#quick-install--update)
  - [SteamOS Installation](#steamos-installation)
  - [Manual Install](#manual-install)
- [Manual Build](#manual-build)
- [MangoHud FPS limiting](#mangohud-fps-limiting)
- [Uninstall Instructions](#uninstall-instructions)
- [Advanced Configuration](#advanced-configuration)
  - [Desktop App](#desktop-app)
  - [Custom Device Settings](#custom-device-settings)
  - [CPU Boost Controls](#are-there-cpu-boost-controls)
- [Troubleshooting](#troubleshooting)
  - [Steam Deck Troubleshooting](#steam-deck-troubleshooting)
  - [ROG Ally Troubleshooting](#rog-ally-troubleshooting)
  - [Ryzenadj Troubleshooting](#ryzenadj-troubleshooting)
- [Attribution](#attribution)

![plugin image](./img/recent.jpg)

## Features

- per game TDP Profiles (and optional separate AC Power Profiles)
  - custom TDP limits
- Power Governor and Energy Performance Preference controls
- GPU Controls
  - GPU Controls are not available on Intel
- SMT control
- CPU Boost control\*
  - note, AMD devices require a newer kernel for CPU boost controls
  - CPU boost controls appear automatically if it's available
- set TDP on AC Power events and suspend-resume events
- TDP Polling - useful for devices that change TDP in the background
- Desktop App - see [Desktop App Section](#desktop-app) for more details
- Legion Go TDP via WMI calls (allows for TDP control with secure boot)
- ROG Ally TDP via WMI calls (allows for TDP control with secure boot)
- (For ROG Ally) Battery Charge Limit
- etc

## Compatibility

The fork-specific changes are intended for and have been developed around a **Lenovo Legion Go 2 running CachyOS Handheld Edition**. This is the only target setup for these modifications; other handhelds and distributions have not been validated by this fork.

The underlying SimpleDeckyTDP project has existing support for other devices and distributions, but that inherited support should not be taken as a claim that this fork's custom changes have been tested there. Use outside the stated target setup is at your own risk.

The inherited plugin is designed for handheld APUs. It is currently **not compatible with Nvidia or other discrete-GPU systems**. Intel support remains experimental.

## Requirements

### AMD

This plugin builds + ships ryzenadj for TDP control, but will prioritize any pre-installed ryzenadj binary that can be located in your PATH. ChimeraOS, Bazzite Deck Edition, and NobaraOS Deck edition, should already have ryzenadj pre-installed.

Certain devices, such as the Steam Deck, Legion Go + S, ROG Ally, and Ally X, do not need ryzenadj for TDP control.

### Intel (experimental)

Intel support was built for the `intel_pstate` scaling driver, and is still an experimental work in progress.

To check if your system is compatible, run the following in terminal:

```bash
cat /sys/devices/system/cpu/cpufreq/policy*/scaling_driver
```

If the scaling is `intel_pstate`, then your device should be compatible

# Install

### Prerequisites

Decky Loader must already be installed.

### Quick Install / Update

For this fork, use the installable ZIP generated by the repository's **Release** GitHub Actions workflow:

1. Open the repository's [Actions page](https://github.com/Marctraider/SimpleDeckyTDP/actions) and select the latest successful `Release` run for the `feature/mangohud-fps-limits` branch.
2. Download the `SimpleDeckyTDP` workflow artifact and extract that downloaded artifact archive.
3. The extracted artifact contains the actual `SimpleDeckyTDP.zip`. Use this inner ZIP with Decky's install-from-ZIP flow.

**Important:** The workflow artifact download is an outer ZIP that contains the Decky-installable ZIP. Do not select the outer artifact archive itself.

### About the inherited install script

The repository still contains the original upstream `install.sh`. That script downloads releases from `aarron-lee/SimpleDeckyTDP`, not builds from this fork. It therefore does **not** install the customized `Marctraider/SimpleDeckyTDP` branch. Use the GitHub Actions artifact instructions above to install this fork.

### Manual Install

Extract the inner `SimpleDeckyTDP.zip` from the workflow artifact as described above. Unzip that installable package, then move the resulting `SimpleDeckyTDP` folder to your `$HOME/homebrew/plugins` directory

then run:

```
sudo systemctl restart plugin_loader.service
```

## Manual build

Dependencies:

- Node.js v16.14+ and pnpm installed
- fully functional ryzenadj

```bash
git clone --branch feature/mangohud-fps-limits https://github.com/Marctraider/SimpleDeckyTDP.git

cd SimpleDeckyTDP

# if pnpm not already installed
npm install -g pnpm

pnpm install
pnpm update @decky/ui --latest
pnpm run build
```

Afterwards, you can place the entire `SimpleDeckyTDP` folder in the `~/homebrew/plugins` directly, then restart your plugin service

```bash
sudo systemctl restart plugin_loader.service
```

### Uninstall Instructions

In Desktop mode, run the following in terminal:

```bash
sudo rm -rf $HOME/homebrew/plugins/SimpleDeckyTDP
sudo systemctl restart plugin_loader.service
```

## Advanced configuration

### Desktop App

(Experimental) [SimpleDeckyTDP-Desktop App](https://github.com/aarron-lee/SimpleDeckyTDP-Desktop) - Desktop port of SimpleDeckyTDP

Intel support is still a work in progress for the Desktop app

- Note: the Desktop app does not have full feature parity with the Decky Plugin. Certain features cannot be implemented yet, such as:
  - per-game profiles
  - AC Profiles (in the Desktop app, AC Profiles are only supported on select devices)
  - etc

The Desktop App also should not be used simultaneously with the SimpleDeckyTDP decky plugin, you should only use one or the other at any given time.

This is because 2-way communication between the plugin and Desktop app is currently not possible.

### Are there CPU boost controls?

Note, CPU Boost should generally be disabled for the ROG Ally and Ally X, CPU boost is known to cause excessive power draw on the Ally and Ally X

CPU Boost controls require a scaling-driver that supports CPU boost. Many distros, by default, use `amd-pstate-epp` as the scaling driver. You must be on a newer kernel for to get CPU Boost controls on `amd-pstate-epp`

CPU boost controls will appear automatically if they're available

If you previously changed to amd_pstate=passive for to get CPU boost controls on BazziteOS, you can revert it via the following:

```
rpm-ostree kargs --delete-if-present=amd_pstate=passive
```

## Troubleshooting

### TDP Control is not working

First try updating the plugin to the latest version.

```
# update script
curl -L https://github.com/aarron-lee/SimpleDeckyTDP/raw/main/install.sh | sh
```

If this doesn't fix your issue, next try deleting your `$HOME/homebrew/settings/SimpleDeckyTDP/settings.json` file, and rebooting.

If neither works, please create a github issue.

### Buggy behavior after upgrading the plugin to a new version

If you see buggy behavior after upgrading to a new version of the plugin, it might be due to some bad values in an older settings file.

Try deleting the `$HOME/homebrew/settings/SimpleDeckyTDP/settings.json` file.

Note that this will delete any of your saved TDP profiles, so you could optionally copy it somewhere else to keep it as a backup instead.

### My eGPU is being affected by TDP settings

The Steam GPU slider reportedly affects eGPUs, if you are using an eGPU you should disable Steam's GPU toggle.

### Steam Deck troubleshooting

Valve changed the scaling driver from `acpi-cpufreq` to `amd-pstate-epp` in SteamOS version 3.7.5.

This change reportedly causes issues with EPP and CPU boost controls if you already had SDTDP installed. The solution is to fully reset the SDTDP settings via deleting the settings file.

NOTE: this will reset any per-game profiles you have previously made.

```bash
# run this to remove the old settings.json
rm $HOME/homebrew/settings/SimpleDeckyTDP/settings.json
```

### ROG Ally Troubleshooting

The ROG ally has some known issues related to CPU Boost and SMT.

- Suspend often gets borked if you disable SMT
  - SDTDP ships a workaround for the SMT bug on the Ally and Ally X, where it will temporarily turn on SMT before suspend
- CPU boost is reportedly misconfigured on the Ally and causes excessive power usage, disabling CPU boost is recommended

#### Rog Ally Extreme Power Save (aka MCU Powersave)

After enabling Extreme Powersave mode (aka MCU powersave), make sure you're on the latest MCU firmware (319 if original ROG Ally, 314 for the Ally X).

If you encounter issues with suspend, or back buttons not working after suspend-resume, it is likely due to your MCU firmware not being up to date, or your distro shipping old Asus-linux kernel modules.

### Legion Go Troubleshooting

The Legion Go requires using Lenovo's built-in WMI methods for device stability.

This use the Legion Go driver that adds TDP controls in the kernel.

This should also work for the Legion Go S.

### Ryzenadj troubleshooting

Note, SimpleDeckyTDP now ships it's own bundled ryzenadj, but by default the plugin will try to use ryzenadj that is already on the system. if `which ryzenadj` in terminal outputs a value, that will be used by the plugin.

The bundled ryzenadj can be found at `$HOME/homebrew/plugins/SimpleDeckyTDP/bin/ryzenadj`

To test your ryzenadj, try the following:

```
$ sudo ryzenadj -a 14000 -b 14000 -c 14000
```

the command above sets 14W TDP. You should see the following if sucessful:

```
Sucessfully set stapm_limit to 14000
Sucessfully set fast_limit to 14000
Sucessfully set slow_limit to 14000
```

If you don't see the success messages, your ryzenadj is most likely not working or configured for your device.

You can also test by running the following:

```
$ sudo ryzenadj -i
```

This should print out a table that looks something like the following:

```
CPU Family: Rembrandt
SMU BIOS Interface Version: 18
Version: v0.13.0
PM Table Version: 450005
|        Name         |   Value   |     Parameter      |
|---------------------|-----------|--------------------|
| STAPM LIMIT         |     8.000 | stapm-limit        |
| STAPM VALUE         |     0.062 |                    |
```

If you see an error, you may need to set `iomem=relaxed` as a boot parameter for your kernel, or disable secure boot.

Note that if you have SELinux + early lockdown enabled, ryzenadj will not work when trying to set TDP.

For Bazzite users, you can enable `iomem=relaxed` via running the following:

```bash
# for Bazzite users
rpm-ostree kargs --append-if-missing=iomem=relaxed
```

If you later want to remove the karg, run:

```bash
# for Bazzite users
rpm-ostree kargs --delete-if-present="iomem=relaxed"
```

# Attribution

Thanks to the following for making this plugin possible:

- [PowerControl](https://github.com/mengmeet/PowerControl/)
- [hhd-adjustor](https://github.com/hhd-dev/adjustor/)
- [hhd-hwinfo](https://github.com/hhd-dev/hwinfo)
- [decky loader](https://github.com/SteamDeckHomebrew/decky-loader/)
- [ryzenadj](https://github.com/FlyGoat/RyzenAdj)

As well as a big shoutout to SteamFork folks for troubleshooting and testing Intel support


## MangoHud FPS limiting

SimpleDeckyTDP can manage MangoHud's FPS limiter using the currently active TDP profile. The enable state, target FPS (1–144) and limiter method are saved with the profile. This supports the default profile, per-game profiles and optional separate AC/DC profiles.

### Limiter methods

- **Early (Frame pacing):** applies the limit earlier in the frame cycle, with the emphasis on consistent frame delivery and frame pacing.
- **Late (Low latency):** applies the limit later in the frame cycle, with the emphasis on reducing input latency.

These are two limiter timing strategies, not different maximum-FPS capabilities. Which feels best can depend on the game, frame rate and display setup.

### MangoHud injection and configuration

MangoHud must already be installed and injected into each game that should be limited. The usual per-game Steam launch option is:

```text
mangohud %command%
```

A system-wide or per-game environment setup can also enable MangoHud injection. SimpleDeckyTDP writes `no_display` to the shared MangoHud configuration automatically, keeping the HUD hidden while the FPS limiter remains active. The limiter still requires the MangoHud layer to be loaded in the game's rendering process.

The plugin does **not** install MangoHud, enable global injection, manage `MANGOHUD=1`, display an overlay, or modify Gamescope's independent FPS limiter. It writes `no_display` plus the active profile's `fps_limit` and `fps_limit_method` values to the shared MangoHud configuration. When the limiter is disabled, it writes `fps_limit=0`.

### Configuration-file handling on CachyOS Handheld

On CachyOS Handheld, SimpleDeckyTDP uses Decky's `DECKY_USER_HOME` to resolve the Steam user's home directory for `~/.config/MangoHud/MangoHud.conf`. This avoids using `/root` when the Decky plugin runs with root privileges. If the plugin has to create the configuration directory or file, it assigns ownership and permissions so the regular handheld user and MangoHud can access it.

The plugin preserves other existing MangoHud configuration lines and updates the same file in place so MangoHud can reload it. A higher-priority per-application MangoHud configuration can override settings from the shared configuration, so check for one if a profile's FPS limit does not take effect.

