# Rat Rig Dual Beacon 500 IDEX Config

Public configuration package for Tinman's Rat Rig V-Core 4 500 IDEX build with dual Beacon probing, modular Klipper config, adaptive heat soak, chamber control, RGB/status macros, camera XY helpers, and host-side PLR support.

This repository is intended to preserve the latest known software state from this Mac while the machine is offline. It is not a generic drop-in RatOS profile. Hardware pins, serial IDs, toolhead wiring, Beacon behavior, and macros are specific to this printer.

## Contents

- `printer_data/config/` - current Klipper, Moonraker, Crowsnest, Sonar, KlipperScreen, macro, Beacon, chamber, RGB, and helper-script files.
- `printer_data/config/Dual_Beacon_Calibration.cfg` - active include restored from the latest live capture because `printer.cfg` references it.
- `klipper-modified/` - modified Klipper/RatOS Python files used for the custom IDEX/hybrid CoreXY stack.
- `calibration/` - later dual-Beacon XY calibration helper retained as a reference tool.
- `docs/` - macro guides, engineering report, PLR notes, source map, and install guidance.
- `reference/live-state/` - saved-variable state from the latest live capture for reference only.

## Quick Install Shape

1. Back up the existing printer first.
2. Copy `printer_data/config/` to `~/printer_data/config/` on the Rat Rig.
3. Install the matching modified files from `klipper-modified/` only into a compatible Klipper/RatOS tree.
4. Confirm device serials, CAN/USB paths, thermistor pins, heater pins, and endstop pins before enabling heaters or motion.
5. Restart Klipper and Moonraker, then run read-only status macros before homing or heating.

See `docs/INSTALL.md` before using this on hardware.

## Safety

This config controls heaters, high-power fans, IDEX motion, Beacon contact probing, and chamber hardware. Treat it like machine firmware: read the pin map, validate the wiring, and never run heater or motion macros unattended after a fresh install.

