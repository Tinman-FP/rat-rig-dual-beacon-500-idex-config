# Source Map

This repo was assembled on 2026-07-15 from the latest Rat Rig software artifacts found on this Mac.

## Primary config source

- Source: `/Users/williamtinney/Downloads/ratrig_config`
- Destination: `printer_data/config/`
- Role: current modular Rat Rig configuration baseline.
- Notes: backup files, old monolithic snapshots, and timestamped temporary copies were intentionally omitted.

## Restored active include

- Source: `/Users/williamtinney/Downloads/ratrig_live_config_20260529_075443/Dual_Beacon_Calibration.cfg`
- Destination: `printer_data/config/Dual_Beacon_Calibration.cfg`
- Role: active include referenced by current `printer.cfg` but missing from the primary config folder.

## PLR support

- Source: `/Users/williamtinney/Downloads/ratrig_live_config_20260529_075443/scripts/codex_plr_tool.py`
- Source: `/Users/williamtinney/Downloads/ratrig_live_config_20260529_075443/scripts/codex_plr_monitor.py`
- Destination: `printer_data/config/scripts/`
- Role: host-side power-loss-recovery snapshot and recovery-plan tooling.
- Notes: runtime JSON state and `__pycache__` files were intentionally omitted.

## PLR documentation

- Source: `/Users/williamtinney/Downloads/ratrig_live_config_20260529_075443/codex_plr/*.md`
- Destination: `docs/plr/`

## Modified Klipper and RatOS files

- Source: `/Users/williamtinney/Library/CloudStorage/Dropbox/3D Printing/Rat Rig/Klipper mainline/idex_modes.py.docx`
- Destination: `klipper-modified/mainline/klippy/kinematics/idex_modes.py`
- Source: `/Users/williamtinney/Library/CloudStorage/Dropbox/3D Printing/Rat Rig/Klipper mainline/hybrid_corexy.py.docx`
- Destination: `klipper-modified/mainline/klippy/kinematics/hybrid_corexy.py`
- Source: `/Users/williamtinney/Library/CloudStorage/Dropbox/3D Printing/Rat Rig/CFG Files/Ratos_Homing.py.docx`
- Destination: `klipper-modified/ratos/klippy/extras/ratos_homing.py`
- Source: `/Users/williamtinney/Library/CloudStorage/Dropbox/3D Printing/Rat Rig/CFG Files/ratos_idex_modes.py.docx`
- Destination: `klipper-modified/ratos/klippy/kinematics/idex_modes.py`
- Source: `/Users/williamtinney/Library/CloudStorage/Dropbox/3D Printing/Rat Rig/CFG Files/ratos_hybrid_corexy.py.docx`
- Destination: `klipper-modified/ratos/klippy/kinematics/hybrid_corexy.py`

The `.docx` wrappers were extracted to plain Python source files for version control.

## Later calibration reference

- Source: `/Users/williamtinney/Documents/Codex/2026-05-22/on-the-qidi-i-am-attempting/ratrig_dual_beacon_xy/RatRig_Dual_Beacon_XY_Calibration.cfg`
- Destination: `calibration/RatRig_Dual_Beacon_XY_Calibration.cfg`
- Role: later dense XY dual-Beacon calibration helper, kept as reference.

## Existing reports and macro guides

- Source: `/Users/williamtinney/Applications/Flightops_Tracker/docs/RatRig_Original_RatOS_vs_Current_Build_Report.txt`
- Source: `/Users/williamtinney/Applications/Flightops_Tracker/docs/RatRig_Macro_Guide.txt`
- Source: `/Users/williamtinney/Applications/Flightops_Tracker/docs/RatRig_Macro_Quick_Reference_One_Page.txt`
- Destination: `docs/`

