#!/usr/bin/env python3
"""Read Rat Rig PLR snapshots and generate a conservative recovery plan."""

from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path
from typing import Any


def load_snapshot(path: Path) -> dict[str, Any]:
    with path.expanduser().open("r", encoding="utf-8") as handle:
        return json.load(handle)


def load_best_available_snapshot(path: Path) -> tuple[dict[str, Any] | None, Path | None]:
    expanded = path.expanduser()
    if expanded.exists():
        return load_snapshot(expanded), expanded
    state_dir = expanded.parent
    for fallback in [
        "codex_plr_last_terminal.json",
        "codex_plr_last_non_printing.json",
        "codex_plr_heartbeat.json",
    ]:
        candidate = state_dir / fallback
        if candidate.exists():
            return load_snapshot(candidate), candidate
    return None, None


def fmt_temp(obj: dict[str, Any] | None) -> str:
    if not obj:
        return "n/a"
    return f"{float(obj.get('temperature', 0.0)):.1f}/{float(obj.get('target', 0.0)):.1f}C"


def status_text(snapshot: dict[str, Any]) -> str:
    ps = snapshot.get("print_stats") or {}
    vsd = snapshot.get("virtual_sdcard") or {}
    file_info = snapshot.get("file") or {}
    toolhead = snapshot.get("toolhead") or {}
    heaters = snapshot.get("heaters") or {}
    gcode_move = snapshot.get("gcode_move") or {}
    lines = [
        f"Snapshot: {snapshot.get('created_at', 'unknown')}",
        f"Recoverable: {bool(snapshot.get('recoverable'))} ({snapshot.get('reason', '')})",
        f"File: {ps.get('filename') or file_info.get('path') or 'n/a'}",
        f"Byte position: {vsd.get('file_position', 0)} / {vsd.get('file_size', 0)}",
        f"Progress: {float(vsd.get('progress') or 0.0) * 100:.2f}%",
        f"Layer: {(ps.get('info') or {}).get('current_layer')} / {(ps.get('info') or {}).get('total_layer')}",
        f"Homed axes: {toolhead.get('homed_axes', '')}",
        f"Active extruder: {toolhead.get('extruder', 'n/a')}",
        f"Toolhead position: {toolhead.get('position')}",
        f"G-code position: {gcode_move.get('gcode_position')}",
        f"Bed: {fmt_temp(heaters.get('heater_bed'))}",
        f"T0: {fmt_temp(heaters.get('extruder'))}",
        f"T1: {fmt_temp(heaters.get('extruder1'))}",
    ]
    warnings = snapshot.get("warnings") or []
    if warnings:
        lines.append("Warnings:")
        lines.extend(f"- {warning}" for warning in warnings)
    context = (file_info.get("context") or {})
    previous_lines = context.get("previous_lines") or []
    next_lines = context.get("next_lines") or []
    if previous_lines or next_lines:
        lines.append("G-code context near saved byte:")
        for line in previous_lines[-3:]:
            lines.append(f"  before: {line}")
        for line in next_lines[:3]:
            lines.append(f"  next:   {line}")
    return "\n".join(lines)


def quoted_gcode_filename(snapshot: dict[str, Any]) -> str:
    ps = snapshot.get("print_stats") or {}
    filename = str(ps.get("filename") or "")
    return filename.replace('"', '\\"')


def build_plan(snapshot: dict[str, Any]) -> str:
    ps = snapshot.get("print_stats") or {}
    vsd = snapshot.get("virtual_sdcard") or {}
    toolhead = snapshot.get("toolhead") or {}
    gcode_move = snapshot.get("gcode_move") or {}
    heaters = snapshot.get("heaters") or {}
    fans = snapshot.get("fans") or {}
    filename = quoted_gcode_filename(snapshot)
    pos = int(vsd.get("file_position") or 0)
    active_extruder = str(toolhead.get("extruder") or "extruder")
    tool = "T1" if active_extruder == "extruder1" else "T0"
    bed_target = float((heaters.get("heater_bed") or {}).get("target") or 0.0)
    hotend_target = float((heaters.get(active_extruder) or {}).get("target") or 0.0)
    gpos = gcode_move.get("gcode_position") or [0, 0, 0, 0]
    speed_factor = float(gcode_move.get("speed_factor") or 1.0)
    extrude_factor = float(gcode_move.get("extrude_factor") or 1.0)
    absolute_coordinates = bool(gcode_move.get("absolute_coordinates", True))
    absolute_extrude = bool(gcode_move.get("absolute_extrude", True))

    fan_lines = []
    for name, obj in fans.items():
        if not obj or "speed" not in obj:
            continue
        speed = float(obj.get("speed") or 0.0)
        if name == "fan":
            fan_lines.append(f"M106 S{round(speed * 255)}")
        elif name.startswith("fan_generic "):
            fan = name.split(" ", 1)[1]
            fan_lines.append(f"SET_FAN_SPEED FAN={fan} SPEED={speed:.3f}")

    lines = [
        "; Codex Rat Rig PLR staged recovery plan",
        f"; Generated: {datetime.now().isoformat(timespec='seconds')}",
        "; This is intentionally not an automatic resume.",
        "; Verify the part is still bonded, axes are clear, and Z is safe before using it.",
        "",
        f"; Source file: {filename}",
        f"; Saved byte position: {pos}",
        f"; Saved G-code position: {gpos}",
        "",
        f"M140 S{bed_target:.1f}",
        f"M104 S{hotend_target:.1f}",
        tool,
        "G90" if absolute_coordinates else "G91",
        "M82" if absolute_extrude else "M83",
        f"M220 S{speed_factor * 100:.1f}",
        f"M221 S{extrude_factor * 100:.1f}",
    ]
    lines.extend(fan_lines)
    lines.extend(
        [
            "",
            "; Stop here and perform physical recovery:",
            "; 1. Home XY only if the parked tool and part geometry make that safe.",
            "; 2. Re-establish Z manually or with a known-safe Beacon/contact workflow away from the part.",
            "; 3. Heat the bed/nozzle to the targets above.",
            "; 4. Prime/wipe manually.",
            "; 5. Only then run the byte-level resume commands below.",
            "",
            "; M23 \"" + filename + "\"",
            f"; M26 S{pos}",
            "; M24",
        ]
    )
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--snapshot",
        default="~/printer_data/config/codex_plr/codex_plr_latest.json",
        help="Path to codex_plr_latest.json",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status")
    plan = sub.add_parser("make-plan")
    plan.add_argument("--output", default="~/printer_data/config/codex_plr/codex_plr_recovery_plan.gcode")
    args = parser.parse_args()

    snapshot, source_path = load_best_available_snapshot(Path(args.snapshot))
    if snapshot is None:
        print("No PLR snapshot files found yet. The monitor will create one during the next virtual SD print.")
        return 0
    if args.command == "status":
        if source_path is not None and source_path.name != "codex_plr_latest.json":
            print(f"No active recovery snapshot yet; showing {source_path.name}.\n")
        print(status_text(snapshot))
        return 0
    if args.command == "make-plan":
        if not snapshot.get("recoverable"):
            print("Refusing to write a recovery plan because the latest available snapshot is not recoverable.")
            print(status_text(snapshot))
            return 2
        output = Path(args.output).expanduser()
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(build_plan(snapshot), encoding="utf-8")
        print(f"Wrote {output}")
        return 0
    raise AssertionError(args.command)


if __name__ == "__main__":
    raise SystemExit(main())
