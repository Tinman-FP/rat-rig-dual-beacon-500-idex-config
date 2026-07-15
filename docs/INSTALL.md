# Install Notes

This repo is machine-specific. Do not install it on another printer without auditing every heater, fan, motor, probe, and sensor pin first.

## Recommended installation

1. On the printer, create a full backup:

   ```bash
   cd ~/printer_data
   tar -czf ~/ratrig-printer-data-backup-$(date +%Y%m%d-%H%M%S).tgz config
   ```

2. Copy the config package:

   ```bash
   rsync -av printer_data/config/ pi@<printer-host>:~/printer_data/config/
   ```

3. Confirm the absolute symlinks:

   - `printer_data/config/mainsail.cfg` points to `/home/pi/mainsail-config/mainsail.cfg`
   - `printer_data/config/timelapse.cfg` points to `/home/pi/moonraker-timelapse/klipper_macro/timelapse.cfg`

   These are intentionally preserved from the source machine. If the target does not have those packages installed, install them or replace the symlinks with known-good local copies.

4. Install modified Klipper/RatOS files only after confirming the target Klipper version and file layout:

   ```bash
   # Example layout only. Inspect before copying.
   rsync -av klipper-modified/mainline/ ~/klipper/
   ```

5. Restart services:

   ```bash
   sudo systemctl restart klipper moonraker
   sudo systemctl restart crowsnest sonar 2>/dev/null || true
   ```

6. Validate without moving:

   ```gcode
   STATUS
   PRINTER_HEALTH
   SENSOR_STATUS
   OPS_COUNTER_STATUS
   ```

7. Validate motion and probing only after the printer is physically clear.

## Notes

- `reference/live-state/variables_20260529_075443.cfg` is not installed by default. It is retained only as evidence of the latest captured saved-variable state.
- The active `variables.cfg` in `printer_data/config/` is the current empty file from `/Users/williamtinney/Downloads/ratrig_config`.
- The PLR scripts are host-side advisory tools. They do not provide MCU-backed power-loss recovery.

