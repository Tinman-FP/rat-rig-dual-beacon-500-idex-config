# Rat Rig PLR Hardening - 2026-07-20

This update brings the offline Rat Rig PLR package closer to the Plus 4 / Max EZ
fail-closed model while keeping the config safe to load on an offline machine.

## What Changed

- `START_PRINT_ADV` now arms PLR with `PLR_BEGIN_PRINT`.
- `PRINT_END` now disarms PLR with `PLR_END_PRINT`.
- `CANCEL_ACTIONS` disarms PLR with `PLR_CANCEL_PRINT`.
- `DETECT_INTERRUPTION` runs during `_STARTUP_DEFAULTS` and reports any saved
  interrupted-print state.
- `RESUME_INTERRUPTED` now routes only to `CODEX_PLR_PRECHECK`.
- `CODEX_PLR_START` is locked and intentionally cannot move the machine.
- Both `LAYER_CHANGE` and `_ON_LAYER_CHANGE` route into one de-duplicated layer
  hook so all current Rat Rig slicer profiles can produce PLR snapshots.
- `PLR_SNAPSHOT` now saves layer, XYZ, active tool, file name/path, byte position,
  file size, bed/hotend/chamber targets, tracked T0/T1 carriage positions, IDEX
  sync mode, and the `was_interrupted` latch.
- `CODEX_PLR_PRECHECK` refuses recovery state if either T0 or T1 carriage
  position is unknown.
- The modified RatOS/mainline `idex_modes.py` files now expose
  `carriage_0_position`, `carriage_1_position`, and `axes_positions` through
  `dual_carriage` status for host-side PLR snapshots.
- `codex_plr_monitor.py` now uses dynamic Moonraker object discovery and records
  heaters, fans, temperature sensors, Beacon objects, display state, idle state,
  and the last recoverable snapshot.
- `codex_plr_tool.py` now supports:
  - `status`
  - `precheck`
  - `make-plan`
  - `archive`
  - `clear --yes`
- `systemd/codex-plr-monitor.service.example` now uses the correct `--moonraker`
  argument, a 2 second poll interval, and low CPU/IO priority.
- `PLR_Shell.cfg` is staged as an optional shell bridge. Leave it disabled until
  `gcode_shell_command` is installed and verified.

## Install On The Rat Rig

After the Rat Rig is online:

```bash
cd /path/to/rat-rig-dual-beacon-500-idex-config
git pull
chmod +x /home/pi/printer_data/config/scripts/codex_plr_monitor.py
chmod +x /home/pi/printer_data/config/scripts/codex_plr_tool.py
sudo cp systemd/codex-plr-monitor.service.example /etc/systemd/system/codex-plr-monitor.service
sudo systemctl daemon-reload
sudo systemctl enable --now codex-plr-monitor.service
```

If the repo is not checked out on the Pi, copy `printer_data/config/` into
`/home/pi/printer_data/config/` first, then run the service install from wherever
the repo was copied.

## Validation

Run these with no print active:

```bash
/home/pi/printer_data/config/scripts/codex_plr_tool.py status
/home/pi/printer_data/config/scripts/codex_plr_tool.py precheck
```

Expected result before any interrupted print exists:

- `status` should show no active recovery snapshot or a non-recoverable idle
  snapshot.
- `precheck` should refuse because no interrupted print is recorded.
- `RESUME_INTERRUPTED` in the Klipper console should refuse without movement.

During a controlled test print:

- `PLR_STATUS` should show `interrupted=True`, a nonzero byte position after the
  first layer snapshot, and the current file name.
- After a normal `PRINT_END`, `PLR_STATUS` should show `interrupted=False`.
- After an emergency stop/restart during a print, `DETECT_INTERRUPTION` should
  prompt for `CODEX_PLR_PRECHECK`.
- `PLR_STATUS` should show both T0 and T1 positions with `known=1`.
- Host `codex_plr_tool.py precheck` should show both IDEX positions. It should
  refuse if either position is unknown.

## Virtual SD Durability Patch

The current macro/monitor package records the virtual SD byte position through
Moonraker and save variables. For the Plus 4 / Max EZ level of durability, the
Rat Rig also needs a small Klipper `virtual_sdcard.py` patch on the Pi:

- add configurable `plr_enabled`
- add configurable `plr_record_path`
- add configurable `plr_save_every_n_lines`
- write the current processed G-code line to `plr_record`
- flush and `fsync()` that record at a conservative interval, currently every
  50 lines

Do not apply a blind patch while the printer is offline. RatOS/Klipper versions
can differ, and this file must be patched against the exact live
`~/klipper/klippy/extras/virtual_sdcard.py` or RatOS equivalent.

After that patch is installed, these optional commented settings can be added
under `[virtual_sdcard]` in `System.cfg`:

```ini
# plr_enabled: True
# plr_record_path: /home/pi/printer_data/config/codex_plr/plr_record
# plr_save_every_n_lines: 50
```

Leave them commented until the code patch is present, because stock Klipper will
reject unknown options.

## Credits

- William Tinney / Tinman-FP: machine owner, IDEX requirements, safety review,
  printer-specific validation plan, and final release decision.
- OpenAI Codex / GPT-5: PLR macro/tool hardening, IDEX position tracking design,
  documentation, simulator validation, and GitHub packaging assistance.
- Klipper, RatOS, Rat Rig, Beacon, Moonraker, and Mainsail contributors: upstream
  firmware, printer-control, probing, API, and UI foundations used by this
  package.
