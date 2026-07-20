#!/usr/bin/env python3
"""Read Rat Rig PLR snapshots and generate a conservative recovery plan."""

from __future__ import annotations

import argparse
import ast
import json
import os
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


STATE_DIR = Path(os.environ.get("CODEX_PLR_STATE_DIR", "~/printer_data/config/codex_plr")).expanduser()
GCODE_ROOT = Path(os.environ.get("CODEX_PLR_GCODE_ROOT", "~/printer_data/gcodes")).expanduser()
VARIABLES_FILE = Path(
    os.environ.get("CODEX_PLR_VARIABLES_FILE", "~/printer_data/config/variables.cfg")
).expanduser()
PLR_DIR = GCODE_ROOT / ".plr"
LOCKED_RUNFILE = PLR_DIR / "plr.gcode"
PLAN_FILE = PLR_DIR / "codex_plr_plan.gcode"
REPORT_FILE = STATE_DIR / "codex_plr_precheck_report.txt"
PRECHECK_FILE = STATE_DIR / "codex_plr_precheck.json"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{time.monotonic_ns()}.tmp")
    with tmp.open("w", encoding="utf-8") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    tmp.replace(path)


def atomic_write_json(path: Path, data: dict[str, Any]) -> None:
    atomic_write(path, json.dumps(data, indent=2, sort_keys=True) + "\n")


def parse_value(raw: str) -> Any:
    raw = raw.strip()
    try:
        return ast.literal_eval(raw)
    except (SyntaxError, ValueError):
        pass
    if raw == "True":
        return True
    if raw == "False":
        return False
    try:
        if "." in raw:
            return float(raw)
        return int(raw)
    except ValueError:
        return raw.strip("'\"")


def parse_saved_variables(path: Path = VARIABLES_FILE) -> dict[str, Any]:
    values: dict[str, Any] = {}
    if not path.exists():
        return values
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line or line.startswith("[") or " = " not in line:
            continue
        key, value = line.split(" = ", 1)
        values[key.strip()] = parse_value(value)
    return values


def truthy(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def snapshot_variables(snapshot: dict[str, Any]) -> dict[str, Any]:
    save_variables = snapshot.get("save_variables") or {}
    values = save_variables.get("variables") or {}
    return values if isinstance(values, dict) else {}


def as_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def as_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def idex_position_state(snapshot: dict[str, Any], values: dict[str, Any] | None = None) -> dict[str, Any]:
    if values is None:
        values = snapshot_variables(snapshot)
    dual = snapshot.get("dual_carriage") or {}
    dual_t0 = dual.get("carriage_0_position")
    dual_t1 = dual.get("carriage_1_position")
    axes_positions = dual.get("axes_positions")
    if dual_t0 is None and isinstance(axes_positions, list) and len(axes_positions) >= 2:
        dual_t0 = axes_positions[0]
        dual_t1 = axes_positions[1]

    t0_known = truthy(values.get("plr_t0_known"))
    t1_known = truthy(values.get("plr_t1_known"))
    t0_x = as_float(values.get("plr_t0_x"))
    t1_x = as_float(values.get("plr_t1_x"))
    if dual_t0 is not None:
        t0_x = as_float(dual_t0)
        t0_known = True
    if dual_t1 is not None:
        t1_x = as_float(dual_t1)
        t1_known = True

    return {
        "t0": {
            "x": t0_x,
            "y": as_float(values.get("plr_t0_y")),
            "z": as_float(values.get("plr_t0_z")),
            "known": t0_known,
        },
        "t1": {
            "x": t1_x,
            "y": as_float(values.get("plr_t1_y")),
            "z": as_float(values.get("plr_t1_z")),
            "known": t1_known,
        },
        "sync_mode": as_int(values.get("plr_idex_sync_mode")),
        "dual_carriage": dual,
    }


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


def load_recoverable_snapshot(path: Path) -> tuple[dict[str, Any] | None, Path | None]:
    snapshot, source = load_best_available_snapshot(path)
    if snapshot and snapshot.get("recoverable"):
        return snapshot, source
    candidate = path.expanduser().parent / "codex_plr_last_recoverable.json"
    if candidate.exists():
        last = load_snapshot(candidate)
        if last.get("recoverable"):
            return last, candidate
    return snapshot, source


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
    capture = snapshot.get("capture") or {}
    idex = idex_position_state(snapshot)
    lines = [
        f"Snapshot: {snapshot.get('created_at', 'unknown')}",
        f"Recoverable: {bool(snapshot.get('recoverable'))} ({snapshot.get('reason', '')})",
        f"Capture interval: {capture.get('poll_interval_seconds', 'n/a')}s",
        f"File: {ps.get('filename') or file_info.get('path') or 'n/a'}",
        f"Byte position: {vsd.get('file_position', 0)} / {vsd.get('file_size', 0)}",
        f"Progress: {float(vsd.get('progress') or 0.0) * 100:.2f}%",
        f"Layer: {(ps.get('info') or {}).get('current_layer')} / {(ps.get('info') or {}).get('total_layer')}",
        f"Homed axes: {toolhead.get('homed_axes', '')}",
        f"Active extruder: {toolhead.get('extruder', 'n/a')}",
        f"Toolhead position: {toolhead.get('position')}",
        f"G-code position: {gcode_move.get('gcode_position')}",
        (
            "IDEX positions: "
            f"T0 X={idex['t0']['x']:.2f} Y={idex['t0']['y']:.2f} Z={idex['t0']['z']:.2f} known={idex['t0']['known']}; "
            f"T1 X={idex['t1']['x']:.2f} Y={idex['t1']['y']:.2f} Z={idex['t1']['z']:.2f} known={idex['t1']['known']}; "
            f"sync_mode={idex['sync_mode']}"
        ),
        f"Dual carriage: {idex['dual_carriage'] or 'n/a'}",
        f"Bed: {fmt_temp(heaters.get('heater_bed'))}",
        f"T0: {fmt_temp(heaters.get('extruder'))}",
        f"T1: {fmt_temp(heaters.get('extruder1'))}",
    ]
    extra_heaters = [
        f"{name}: {fmt_temp(obj)}"
        for name, obj in sorted(heaters.items())
        if name not in {"heater_bed", "extruder", "extruder1"}
    ]
    if extra_heaters:
        lines.append("Additional heaters:")
        lines.extend(f"- {line}" for line in extra_heaters)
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
    file_info = snapshot.get("file") or {}
    context = file_info.get("context") or {}
    idex = idex_position_state(snapshot)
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

    validation_lines = [
        "; Validation snapshot:",
        f"; - File exists: {file_info.get('exists')}",
        f"; - Snapshot file size: {file_info.get('size', 'n/a')}",
        f"; - VSD file size: {vsd.get('file_size', 'n/a')}",
        f"; - Head hash: {file_info.get('sha256_head_64k', 'n/a')}",
        f"; - Near-position hash: {file_info.get('sha256_near_position_64k', 'n/a')}",
        f"; - Tail hash: {file_info.get('sha256_tail_64k', 'n/a')}",
        f"; - Line start before/at saved byte: {context.get('line_start_before_or_at_position')}",
        f"; - Next line start after saved byte: {context.get('next_line_start_after_position')}",
    ]
    previous_lines = context.get("previous_lines") or []
    next_lines = context.get("next_lines") or []
    if previous_lines or next_lines:
        validation_lines.append("; G-code context:")
        for line in previous_lines[-3:]:
            validation_lines.append(f";   before: {line}")
        for line in next_lines[:3]:
            validation_lines.append(f";   next:   {line}")

    lines = [
        "; Codex Rat Rig PLR staged recovery plan",
        f"; Generated: {datetime.now().isoformat(timespec='seconds')}",
        "; This is intentionally not an automatic resume.",
        "; Snapmaker-grade automatic PLR needs MCU-flashed stepper/Z state.",
        "; Rat Rig currently has host-side state only, so Z must be re-established manually.",
        "",
        f"; Source file: {filename}",
        f"; Saved byte position: {pos}",
        f"; Saved G-code position: {gpos}",
        f"; Saved active extruder: {active_extruder}",
        (
            f"; Saved IDEX positions: T0 X={idex['t0']['x']:.2f} Y={idex['t0']['y']:.2f} "
            f"Z={idex['t0']['z']:.2f} known={idex['t0']['known']}; "
            f"T1 X={idex['t1']['x']:.2f} Y={idex['t1']['y']:.2f} "
            f"Z={idex['t1']['z']:.2f} known={idex['t1']['known']}"
        ),
        f"; Saved IDEX sync mode: {idex['sync_mode']}",
        f"; Dual carriage snapshot: {idex['dual_carriage'] or 'n/a'}",
        "",
        *validation_lines,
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
            "; 2. Re-establish Z manually or with a known-safe Beacon/contact workflow away from the part/print.",
            "; 3. Confirm the nozzle is clear and prime/wipe manually.",
            "; 4. Confirm the file hashes/context above still match the printed file.",
            "; 5. Only then consider the byte-level resume commands below.",
            "",
            "; M23 \"" + filename + "\"",
            f"; M26 S{pos}",
            "; M24",
        ]
    )
    return "\n".join(lines) + "\n"


def resolve_existing_gcode_path(snapshot: dict[str, Any]) -> Path | None:
    ps = snapshot.get("print_stats") or {}
    file_info = snapshot.get("file") or {}
    candidates: list[Path] = []
    file_path = file_info.get("path")
    if file_path:
        candidates.append(Path(str(file_path)))
    filename = ps.get("filename")
    if filename:
        candidates.append(GCODE_ROOT / str(filename))
    for candidate in candidates:
        candidate = candidate.expanduser()
        if candidate.exists() and candidate.is_file():
            return candidate
    return candidates[0].expanduser() if candidates else None


def gcode_z(snapshot: dict[str, Any], values: dict[str, Any]) -> float:
    gcode_move = snapshot.get("gcode_move") or {}
    pos = gcode_move.get("gcode_position") or []
    if isinstance(pos, list) and len(pos) >= 3:
        try:
            z = float(pos[2])
            if z > 0:
                return z
        except (TypeError, ValueError):
            pass
    for key in ("plr_last_z", "power_resume_z"):
        try:
            z = float(values.get(key) or 0.0)
        except (TypeError, ValueError):
            z = 0.0
        if z > 0:
            return z
    return 0.0


def validate_precheck(snapshot: dict[str, Any], source_path: Path | None) -> dict[str, Any]:
    values = dict(snapshot_variables(snapshot))
    values.update(parse_saved_variables())

    ps = snapshot.get("print_stats") or {}
    vsd = snapshot.get("virtual_sdcard") or {}
    file_info = snapshot.get("file") or {}
    filename = str(ps.get("filename") or Path(str(file_info.get("path") or "")).name)
    byte_position = int(vsd.get("file_position") or 0)
    file_size = int(vsd.get("file_size") or file_info.get("size") or 0)
    z = gcode_z(snapshot, values)
    interrupted = truthy(values.get("was_interrupted"))
    gcode_path = resolve_existing_gcode_path(snapshot)
    idex = idex_position_state(snapshot, values)

    errors: list[str] = []
    warnings: list[str] = [
        "Host-side PLR state does not prove physical nozzle, XY, or Z clearance.",
        "CODEX_PLR_START remains locked until a supervised recovery-start workflow is installed.",
    ]
    if not interrupted:
        errors.append("no interrupted print is recorded in save_variables.was_interrupted")
    if not snapshot.get("recoverable"):
        errors.append(f"snapshot is not recoverable: {snapshot.get('reason', 'no reason recorded')}")
    if not filename:
        errors.append("snapshot has no print filename")
    if byte_position <= 0:
        errors.append("snapshot has no positive virtual_sdcard byte position")
    if file_size > 0 and byte_position > file_size:
        errors.append(f"saved byte position {byte_position} exceeds file size {file_size}")
    if z <= 0:
        errors.append("could not derive a positive saved Z height")
    if not idex["t0"]["known"] or not idex["t1"]["known"]:
        errors.append("tracked T0/T1 carriage positions are incomplete")
    if gcode_path is None:
        errors.append("could not identify a G-code source file")
    elif not gcode_path.exists():
        errors.append(f"G-code source file is not present: {gcode_path}")
    if file_info.get("exists") is False:
        warnings.append("the monitor snapshot recorded file.exists=false at capture time")

    return {
        "schema": "codex.ratrig.plr.precheck.v1",
        "created_at": utc_now(),
        "ok": not errors,
        "errors": errors,
        "warnings": warnings,
        "snapshot_source": str(source_path) if source_path else None,
        "snapshot_created_at": snapshot.get("created_at"),
        "snapshot_reason": snapshot.get("reason"),
        "source_file": str(gcode_path) if gcode_path else None,
        "filename": filename,
        "resume_byte": byte_position,
        "file_size": file_size,
        "resume_z": z,
        "active_extruder": (snapshot.get("toolhead") or {}).get("extruder"),
        "idex_positions": idex,
        "saved_was_interrupted": interrupted,
        "saved_layer": values.get("plr_last_layer"),
        "context": (file_info.get("context") or {}),
        "fingerprint": {
            "sha256_head_64k": file_info.get("sha256_head_64k"),
            "sha256_near_position_64k": file_info.get("sha256_near_position_64k"),
            "sha256_tail_64k": file_info.get("sha256_tail_64k"),
        },
        "start_locked": True,
    }


def precheck_report_text(state: dict[str, Any], snapshot: dict[str, Any]) -> str:
    idex = state.get("idex_positions") or {}
    t0 = idex.get("t0") or {}
    t1 = idex.get("t1") or {}
    lines = [
        "Codex Rat Rig PLR precheck",
        f"Created: {state['created_at']}",
        f"OK: {state['ok']}",
        f"Snapshot: {state.get('snapshot_source') or 'n/a'}",
        f"Snapshot reason: {state.get('snapshot_reason') or 'n/a'}",
        f"Source: {state.get('source_file') or 'n/a'}",
        f"Resume byte: {state['resume_byte']} / {state['file_size']}",
        f"Resume Z: {state['resume_z']}",
        f"Saved layer: {state.get('saved_layer')}",
        f"Active extruder: {state.get('active_extruder') or 'n/a'}",
        (
            "IDEX positions: "
            f"T0 X={as_float(t0.get('x')):.2f} Y={as_float(t0.get('y')):.2f} Z={as_float(t0.get('z')):.2f} known={bool(t0.get('known'))}; "
            f"T1 X={as_float(t1.get('x')):.2f} Y={as_float(t1.get('y')):.2f} Z={as_float(t1.get('z')):.2f} known={bool(t1.get('known'))}"
        ),
        f"IDEX sync mode: {idex.get('sync_mode', 'n/a')}",
        f"Dual carriage: {idex.get('dual_carriage') or 'n/a'}",
        f"was_interrupted: {state['saved_was_interrupted']}",
        "",
    ]
    if state["errors"]:
        lines.append("Errors:")
        lines.extend(f"- {error}" for error in state["errors"])
        lines.append("")
    if state["warnings"]:
        lines.append("Warnings:")
        lines.extend(f"- {warning}" for warning in state["warnings"])
        lines.append("")
    context = state.get("context") or {}
    previous_lines = context.get("previous_lines") or []
    next_lines = context.get("next_lines") or []
    if previous_lines or next_lines:
        lines.append("G-code context:")
        for line in previous_lines[-5:]:
            lines.append(f"  before: {line}")
        for line in next_lines[:5]:
            lines.append(f"  next:   {line}")
        lines.append("")
    lines.extend(
        [
            "Locked output:",
            f"- {LOCKED_RUNFILE}",
            f"- {PLAN_FILE}",
            "",
            "The locked runfile contains no movement. Review the plan, verify the part and travel",
            "corridor physically, then build a deliberate recovery file from the recorded byte anchor.",
            "",
            "Snapshot summary:",
            status_text(snapshot),
        ]
    )
    return "\n".join(lines) + "\n"


def write_locked_runfile(state: dict[str, Any]) -> None:
    idex = state.get("idex_positions") or {}
    t0 = idex.get("t0") or {}
    t1 = idex.get("t1") or {}
    text = "\n".join(
        [
            "; Codex Rat Rig PLR locked runfile",
            f"; Generated: {state['created_at']}",
            "; This file intentionally contains no movement.",
            "; Run CODEX_PLR_PRECHECK and complete physical/Z validation before any resume.",
            f"; Source: {state.get('source_file') or 'n/a'}",
            f"; Resume byte: {state['resume_byte']}",
            f"; Resume Z: {state['resume_z']}",
            (
                f"; IDEX T0: X={as_float(t0.get('x')):.2f} Y={as_float(t0.get('y')):.2f} "
                f"Z={as_float(t0.get('z')):.2f} known={bool(t0.get('known'))}"
            ),
            (
                f"; IDEX T1: X={as_float(t1.get('x')):.2f} Y={as_float(t1.get('y')):.2f} "
                f"Z={as_float(t1.get('z')):.2f} known={bool(t1.get('known'))}"
            ),
            "M118 Codex PLR locked: precheck recorded state, but motion is disabled.",
            "",
        ]
    )
    atomic_write(LOCKED_RUNFILE, text)


def write_precheck_outputs(state: dict[str, Any], snapshot: dict[str, Any]) -> None:
    atomic_write_json(PRECHECK_FILE, state)
    atomic_write(REPORT_FILE, precheck_report_text(state, snapshot))
    write_locked_runfile(state)
    atomic_write(PLAN_FILE, build_plan(snapshot))


def archive_state_files(state_dir: Path) -> Path:
    archive_dir = state_dir / "archive" / datetime.now().strftime("%Y%m%d_%H%M%S")
    archive_dir.mkdir(parents=True, exist_ok=True)
    for pattern in ("codex_plr_*.json*", "codex_plr_*.txt", "codex_plr_*.gcode"):
        for candidate in state_dir.glob(pattern):
            if candidate.is_file():
                shutil.copy2(candidate, archive_dir / candidate.name)
    for candidate in (PLAN_FILE, LOCKED_RUNFILE):
        if candidate.exists():
            shutil.copy2(candidate, archive_dir / candidate.name)
    if VARIABLES_FILE.exists():
        shutil.copy2(VARIABLES_FILE, archive_dir / VARIABLES_FILE.name)
    return archive_dir


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--snapshot",
        default=str(STATE_DIR / "codex_plr_latest.json"),
        help="Path to codex_plr_latest.json",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status")
    sub.add_parser("precheck")
    plan = sub.add_parser("make-plan")
    plan.add_argument("--output", default=str(PLAN_FILE))
    sub.add_parser("archive")
    clear = sub.add_parser("clear")
    clear.add_argument("--yes", action="store_true", help="required confirmation")
    args = parser.parse_args()

    snapshot_path = Path(args.snapshot)
    if args.command == "archive":
        archive = archive_state_files(snapshot_path.expanduser().parent)
        print(f"Archived PLR state files to {archive}")
        return 0
    if args.command == "clear":
        if not args.yes:
            print("Refusing to clear PLR files without --yes.")
            return 2
        state_dir = snapshot_path.expanduser().parent
        archive = archive_state_files(state_dir)
        for candidate in state_dir.glob("codex_plr_*.json*"):
            candidate.unlink()
        for candidate in [REPORT_FILE, PRECHECK_FILE, PLAN_FILE, LOCKED_RUNFILE]:
            try:
                candidate.unlink()
            except FileNotFoundError:
                pass
        print(f"Archived PLR state to {archive}")
        print("Cleared PLR state files. Use CODEX_PLR_CLEAR in Klipper to clear save_variables.")
        return 0

    snapshot, source_path = (
        load_recoverable_snapshot(snapshot_path)
        if args.command in {"make-plan", "precheck"}
        else load_best_available_snapshot(snapshot_path)
    )
    if snapshot is None:
        print("No PLR snapshot files found yet. The monitor will create one during the next virtual SD print.")
        return 0
    if args.command == "status":
        if source_path is not None and source_path.name != "codex_plr_latest.json":
            print(f"No active recovery snapshot yet; showing {source_path.name}.\n")
        print(status_text(snapshot))
        return 0
    if args.command == "precheck":
        state = validate_precheck(snapshot, source_path)
        write_precheck_outputs(state, snapshot)
        print(precheck_report_text(state, snapshot))
        return 0 if state["ok"] else 2
    if args.command == "make-plan":
        if not snapshot.get("recoverable"):
            print("Refusing to write a recovery plan because the latest available snapshot is not recoverable.")
            print(status_text(snapshot))
            return 2
        output = Path(args.output).expanduser()
        output.parent.mkdir(parents=True, exist_ok=True)
        atomic_write(output, build_plan(snapshot))
        print(f"Wrote {output}")
        return 0
    raise AssertionError(args.command)


if __name__ == "__main__":
    raise SystemExit(main())
