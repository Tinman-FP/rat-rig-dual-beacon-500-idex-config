# Rat Rig PLR Notes

Snapmaker's PLR is MCU-backed. It writes host-side print state and asks the MCU
firmware to save stepper positions into flash at the moment power loss is
detected. The Rat Rig does not currently have that firmware support, so this
package records a conservative host-side snapshot instead of forcing an unsafe
automatic resume.

Installed pieces:

- `codex_plr_monitor.py`: polls Moonraker while a virtual SD print is active.
- `codex_plr_tool.py`: reads the last snapshot and writes a staged recovery
  plan.
- `codex-plr-monitor.service`: user-level systemd service for the monitor.
- `Gcode_Macro.cfg`: fail-closed `RESUME_INTERRUPTED`,
  `CODEX_PLR_PRECHECK`, locked `CODEX_PLR_START`, and boot-time
  `DETECT_INTERRUPTION`. For IDEX safety, PLR also tracks both T0 and T1
  carriage positions and refuses precheck if either one is unknown.
- `PLR_Shell.cfg`: optional shell bridge for running the host tool from Klipper
  after `gcode_shell_command` is installed.

Snapshot files are written under:

`~/printer_data/config/codex_plr/`

Useful commands on the Rat Rig:

```bash
~/printer_data/config/scripts/codex_plr_tool.py status
~/printer_data/config/scripts/codex_plr_tool.py precheck
~/printer_data/config/scripts/codex_plr_tool.py make-plan
```

The generated plan intentionally comments out the final `M23` / `M26` / `M24`
resume commands. Do the physical validation first: part still bonded, XY safe to
home, Z reference re-established safely, no blob at the nozzle, and enough heat
to continue.

See `RATRIG_PLR_HARDENING_2026-07-20.md` for install/validation details and the
remaining virtual SD durability patch notes.
