# PLR Archive - Snapmaker U1 To Rat Rig

Date archived: 2026-05-28

## Why This Exists

The Snapmaker U1 successfully offered and completed power-loss recovery on a
live print. We investigated how it worked, captured evidence from the machine,
and built a safe first-stage Rat Rig implementation that records recovery state
without attempting unsafe automatic motion.

## Snapmaker Findings

The Snapmaker PLR is real MCU-backed recovery, not just a slicer/UI trick.

During the recovered print:

- File: `Part Cooling Duct_PLA_9h29m.gcode`
- The failed print stopped around line `1015798`.
- The relevant byte position was `25399251`.
- The interrupted command was:
  `G3 X148.761 Y150.338 I-.803 J-3.903 E.11608`
- Snapmaker MCUs reported `Power loss info saved`.
- Klipper shutdown reason was `mcu: Power loss triggered`.
- On restart, Snapmaker validated the saved PLR environment.
- It restored print state with `PRINT_PL_RESTORE`.
- It reconstructed Z from MCU flash data:
  - Saved Z: `28.54`
  - Calculated/resume Z: `33.54`
- It resumed the original file from byte `25399251`.

The print was still running successfully when checked later:

- Layer: `311 / 413`
- Progress: about `73.6%`
- Active extruder: `extruder3`
- Bed target/current: `80 / 80 C`
- Active nozzle target/current: `260 / 260 C`

## Snapmaker Architecture

Files studied:

- `klippy/extras/virtual_sdcard.py`
- `klippy/extras/power_loss_check.py`
- `klippy/extras/machine_state_manager.py`
- `klippy/extras/pause_resume.py`

Core mechanism:

1. Host-side Klipper records print state into JSON files.
2. MCU firmware records power-loss stepper state into flash.
3. On boot, `power_loss_check` queries MCU flash.
4. `virtual_sdcard.py` validates host state against MCU state.
5. Recovery restores:
   - Original file and byte position
   - G-code coordinate/extrusion state
   - Toolhead position
   - Reconstructed Z
   - Active tool
   - Bed and hotend targets
   - Fan state
   - Pressure advance
   - Flow and speed factors
   - Bed mesh and homing offsets
6. It then resumes SD printing.

Critical point: the MCU-flashed Z stepper state is what makes Snapmaker-grade
automatic PLR possible.

## Rat Rig Findings

The Rat Rig currently has stock-style Klipper virtual SD behavior:

- It supports `M26` byte seeking.
- It does not have Snapmaker's `power_loss_check` MCU firmware commands.
- It does not have MCU-flashed stepper/Z recovery.
- It cannot safely perform full automatic power-loss resume after steppers lose
  power.

There was already a basic PLR macro set in `Gcode_Macro.cfg`, but it only saved
coarse layer/position checkpoints and explicitly did not resume exact G-code.

## Rat Rig Work Completed

Installed on `MonsterRatRig`:

- `~/printer_data/config/scripts/codex_plr_monitor.py`
- `~/printer_data/config/scripts/codex_plr_tool.py`
- `~/.config/systemd/user/codex-plr-monitor.service`
- `~/printer_data/config/codex_plr/RATRIG_PLR_README.md`
- `~/printer_data/config/codex_plr/SNAPMAKER_TO_RATRIG_PLR_DEEP_DIVE.md`

Service state at archive time:

- `codex-plr-monitor.service`: active
- Service enabled: yes
- User lingering: enabled
- Klipper restart required: no
- Motion commands sent: no

The monitor writes to:

`~/printer_data/config/codex_plr/`

Expected files:

- `codex_plr_heartbeat.json`
- `codex_plr_last_non_printing.json`
- `codex_plr_latest.json` once an active virtual SD print is running
- `codex_plr_history.jsonl` once recoverable snapshots exist

Useful Rat Rig commands:

```bash
~/printer_data/config/scripts/codex_plr_tool.py status
~/printer_data/config/scripts/codex_plr_tool.py make-plan
systemctl --user status codex-plr-monitor.service
```

## Current Rat Rig Behavior

Because the Rat Rig was standby when archived, no active recovery snapshot
exists yet. The monitor is correctly writing heartbeat/non-printing status.

When a Rat Rig virtual SD print eventually runs, the monitor should capture:

- File path and file fingerprints
- File byte position and size
- Nearby G-code context
- Print state and layer information if available
- Toolhead position and homed axes
- Active extruder
- G-code position and coordinate modes
- Bed/nozzle targets and actual temperatures
- Fan state
- Bed mesh state
- Save variables

## Safety Boundary

The Rat Rig implementation is intentionally conservative.

It will not automatically resume a print. It can generate a staged recovery
plan, but the final `M23`, `M26`, and `M24` resume commands are commented out.

Before any real recovery attempt:

- Confirm the part is still bonded.
- Confirm the toolhead and gantry are physically clear.
- Confirm XY homing is safe.
- Re-establish Z safely.
- Inspect nozzle condition and purge manually if needed.
- Confirm the saved file still matches the original.

## Next Steps When We Return

1. Finish Rat Rig print-readiness work.
2. Run a small low-risk test print.
3. Confirm `codex_plr_latest.json` appears while printing.
4. Simulate a host-side Klipper restart during a harmless test print.
5. Verify that a staged recovery plan is generated correctly.
6. Only after that, decide whether to pursue true MCU-backed PLR firmware work.

True Snapmaker-grade PLR on the Rat Rig requires firmware-level power-loss
detection and MCU-flashed stepper state, especially Z.
