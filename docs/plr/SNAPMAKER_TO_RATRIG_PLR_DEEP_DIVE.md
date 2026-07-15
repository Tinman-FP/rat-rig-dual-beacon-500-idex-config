# Snapmaker PLR Deep Dive To Rat Rig Implementation

## What The Snapmaker Did

The Snapmaker U1 resumed a real power-loss recovery print. The recovery was not
just a UI prompt and not just `M26` byte seeking.

Captured live after recovery:

- File: `Part Cooling Duct_PLA_9h29m.gcode`
- State: `printing`
- Layer: `305 / 413`
- Byte position: `26797314 / 37370265`
- Progress: about `71.7%`
- Active extruder: `extruder3`

Important log events:

- `03:43:20`: Snapmaker exited the SD print at line `1015798`, byte `25399251`,
  while executing `G3 X148.761 Y150.338 I-.803 J-3.903 E.11608`.
- `09:04:19`: every Snapmaker MCU reported `Power loss info saved`.
- `09:04:20`: Klipper shutdown reason was `mcu: Power loss triggered`.
- `11:24:49`: the restored host environment was accepted as valid.
- `11:29:01`: the machine state changed to `PRINTING` with action
  `PRINT_PL_RESTORE`.
- `11:33:18`: Snapmaker reconstructed saved Z:
  `pl_save_z_pos: 28.54`, calculated Z `33.54`, resume Z `33.54`.
- `11:33:23`: SD print restarted from byte `25399251`.

## Why Snapmaker Can Do This

Snapmaker has a modified Klipper stack:

- `virtual_sdcard.py` records host-side print state into JSON files.
- `power_loss_check.py` asks the MCU firmware to save stepper positions in flash.
- Multiple `[power_loss_check]` sections cover the main MCU and each toolhead MCU.
- Recovery checks that the saved host state and MCU flash state match.
- It reconstructs G-code state, temperatures, fan state, pressure advance, flow
  and speed factors, bed mesh, active tool, file position, and Z position.

The critical part is MCU-backed Z reconstruction. The Snapmaker code calculates
Z from the saved MCU stepper position and previously recorded homing/stepper
data. That is the part the Rat Rig does not currently have.

## Rat Rig Limitation

The Rat Rig is running a stock-style `virtual_sdcard.py`. It has `M26`, so it can
seek a file by byte position, but it does not have:

- MCU power-loss detection/flash commands.
- A matching `power_loss_check` extra.
- A safe automatic Z reconstruction path after steppers lose power.
- Snapmaker's G-code state tracker/replay logic.

For that reason, an automatic true-power-loss resume would be unsafe today. The
safe thing to recreate first is persistent state capture plus a staged recovery
plan.

## Installed On The Rat Rig

Installed to `MonsterRatRig` at `192.168.50.27`:

- `~/printer_data/config/scripts/codex_plr_monitor.py`
- `~/printer_data/config/scripts/codex_plr_tool.py`
- `~/.config/systemd/user/codex-plr-monitor.service`
- `~/printer_data/config/codex_plr/RATRIG_PLR_README.md`

The service is enabled and running as the `pi` user, and user lingering is
enabled so it can start after a reboot without an interactive login. It writes
under:

`~/printer_data/config/codex_plr/`

It records only while a virtual SD print is active or paused. It does not clear a
valid recovery snapshot merely because the printer is standby after a reboot;
that prevents the first post-outage poll from erasing the useful recovery data.

## Current Behavior

The Rat Rig is currently standby, so there is no active recovery snapshot yet.
The monitor is writing heartbeat and non-printing status files.

When the next Rat Rig print is running, the monitor will capture:

- File path, size, mtime, and checksums near the saved byte position.
- `virtual_sdcard.file_position`, `file_size`, and progress.
- `print_stats` filename, state, duration, filament, and layer info if present.
- Toolhead position, homed axes, active extruder.
- G-code position, coordinate mode, extrusion mode, speed/flow factors.
- Bed and hotend targets/temperatures.
- Fan state, bed mesh state, and save variables.
- Nearby G-code context around the saved byte.

Useful commands on the Rat Rig:

```bash
~/printer_data/config/scripts/codex_plr_tool.py status
~/printer_data/config/scripts/codex_plr_tool.py make-plan
```

The generated recovery plan intentionally comments out the final `M23` / `M26` /
`M24` commands. Physical validation must come first.

## Next Step For True Snapmaker-Grade PLR

To reach true automatic PLR on the Rat Rig, the missing piece is firmware-level
support: power-loss detection plus MCU-flashed stepper state, especially Z. Once
that exists, the host-side monitor can evolve into a real restore command rather
than a cautious recovery planner.
