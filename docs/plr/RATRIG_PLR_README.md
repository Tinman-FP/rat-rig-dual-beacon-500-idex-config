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

Snapshot files are written under:

`~/printer_data/config/codex_plr/`

Useful commands on the Rat Rig:

```bash
~/printer_data/config/scripts/codex_plr_tool.py status
~/printer_data/config/scripts/codex_plr_tool.py make-plan
```

The generated plan intentionally comments out the final `M23` / `M26` / `M24`
resume commands. Do the physical validation first: part still bonded, XY safe to
home, Z reference re-established safely, no blob at the nozzle, and enough heat
to continue.
