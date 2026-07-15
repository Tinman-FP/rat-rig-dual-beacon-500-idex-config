#!/usr/bin/env python3
"""Host-side PLR snapshot monitor for Klipper/Moonraker printers.

This does not try to move or resume the printer. It records enough state during
virtual_sdcard prints to make a later recovery decision possible.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import socket
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


DEFAULT_OBJECTS = [
    "print_stats",
    "virtual_sdcard",
    "toolhead",
    "gcode_move",
    "pause_resume",
    "heater_bed",
    "extruder",
    "extruder1",
    "fan",
    "fan_generic part_fan_t0",
    "fan_generic part_fan_t1",
    "bed_mesh",
    "save_variables",
]


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def moonraker_query(base_url: str, objects: list[str], timeout: float) -> dict[str, Any]:
    payload = json.dumps({"objects": {name: None for name in objects}}).encode()
    request = urllib.request.Request(
        base_url.rstrip("/") + "/printer/objects/query",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        body = response.read()
    data = json.loads(body.decode())
    if "result" not in data:
        raise RuntimeError(f"unexpected Moonraker response: {data!r}")
    return data["result"].get("status", {})


def atomic_write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2, sort_keys=True)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    tmp.replace(path)


def append_jsonl(path: Path, data: dict[str, Any], max_bytes: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.stat().st_size > max_bytes:
        rotated = path.with_suffix(path.suffix + ".1")
        if rotated.exists():
            rotated.unlink()
        path.replace(rotated)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(data, sort_keys=True))
        handle.write("\n")


def resolve_gcode_path(status: dict[str, Any], gcodes_dir: Path) -> Path | None:
    vsd = status.get("virtual_sdcard") or {}
    p = vsd.get("file_path")
    if p:
        return Path(p)
    filename = (status.get("print_stats") or {}).get("filename")
    if filename:
        return gcodes_dir / filename
    return None


def digest_file_window(path: Path, start: int, length: int) -> str | None:
    try:
        with path.open("rb") as handle:
            handle.seek(max(start, 0))
            return hashlib.sha256(handle.read(max(length, 0))).hexdigest()
    except OSError:
        return None


def file_fingerprint(path: Path, position: int) -> dict[str, Any]:
    info: dict[str, Any] = {"path": str(path), "exists": path.exists()}
    if not path.exists():
        return info
    try:
        st = path.stat()
    except OSError as exc:
        info["error"] = str(exc)
        return info
    size = st.st_size
    info.update(
        {
            "size": size,
            "mtime": int(st.st_mtime),
            "sha256_head_64k": digest_file_window(path, 0, min(size, 65536)),
            "sha256_near_position_64k": digest_file_window(
                path, max(position - 32768, 0), min(size, 65536)
            ),
            "sha256_tail_64k": digest_file_window(path, max(size - 65536, 0), min(size, 65536)),
        }
    )
    return info


def gcode_context(path: Path, position: int, span: int = 4096) -> dict[str, Any]:
    context: dict[str, Any] = {"position": position}
    if not path.exists():
        return context
    try:
        start = max(position - span, 0)
        with path.open("rb") as handle:
            handle.seek(start)
            chunk = handle.read(span * 2)
    except OSError as exc:
        context["error"] = str(exc)
        return context

    rel = max(position - start, 0)
    before = chunk[:rel].decode("utf-8", errors="replace").splitlines()
    after = chunk[rel:].decode("utf-8", errors="replace").splitlines()
    context["previous_lines"] = before[-5:]
    context["next_lines"] = after[:5]
    return context


def compact_status(status: dict[str, Any], gcodes_dir: Path) -> dict[str, Any]:
    ps = status.get("print_stats") or {}
    vsd = status.get("virtual_sdcard") or {}
    position = int(vsd.get("file_position") or 0)
    gcode_path = resolve_gcode_path(status, gcodes_dir)
    snapshot: dict[str, Any] = {
        "schema": "codex.ratrig.plr.snapshot.v1",
        "created_at": utc_now(),
        "hostname": socket.gethostname(),
        "recoverable": False,
        "reason": "",
        "print_stats": ps,
        "virtual_sdcard": vsd,
        "toolhead": status.get("toolhead"),
        "gcode_move": status.get("gcode_move"),
        "pause_resume": status.get("pause_resume"),
        "heaters": {
            name: status.get(name)
            for name in ["heater_bed", "extruder", "extruder1"]
            if status.get(name) is not None
        },
        "fans": {
            name: status.get(name)
            for name in ["fan", "fan_generic part_fan_t0", "fan_generic part_fan_t1"]
            if status.get(name) is not None
        },
        "bed_mesh": status.get("bed_mesh"),
        "save_variables": status.get("save_variables"),
        "warnings": [],
    }

    state = str(ps.get("state") or "")
    filename = str(ps.get("filename") or "")
    is_active = bool(vsd.get("is_active"))
    if gcode_path is not None:
        snapshot["file"] = file_fingerprint(gcode_path, position)
        snapshot["file"]["context"] = gcode_context(gcode_path, position)

    if state in {"printing", "paused"} and filename and position > 0:
        snapshot["recoverable"] = True
        snapshot["reason"] = "active virtual_sdcard print snapshot"
    elif state in {"complete", "cancelled", "error"} and filename:
        snapshot["reason"] = f"terminal print state: {state}"
    elif is_active and filename and position > 0:
        snapshot["recoverable"] = True
        snapshot["reason"] = "virtual_sdcard active even though print_stats is not printing"
        snapshot["warnings"].append(f"unexpected print_stats.state={state!r}")
    else:
        snapshot["reason"] = f"not an active print: state={state!r}"
    return snapshot


def write_snapshot(state_dir: Path, snapshot: dict[str, Any], history_max_bytes: int) -> None:
    latest = state_dir / "codex_plr_latest.json"
    heartbeat = state_dir / "codex_plr_heartbeat.json"
    history = state_dir / "codex_plr_history.jsonl"
    terminal = state_dir / "codex_plr_last_terminal.json"

    atomic_write_json(heartbeat, {"schema": "codex.ratrig.plr.heartbeat.v1", "last_poll": utc_now()})

    reason = str(snapshot.get("reason") or "")
    ps = snapshot.get("print_stats") or {}
    state = str(ps.get("state") or "")
    filename = str(ps.get("filename") or "")

    if snapshot.get("recoverable"):
        atomic_write_json(latest, snapshot)
        append_jsonl(history, snapshot, history_max_bytes)
    elif state in {"complete", "cancelled", "error"} and filename:
        atomic_write_json(latest, snapshot)
        atomic_write_json(terminal, snapshot)
        append_jsonl(history, snapshot, history_max_bytes)
    else:
        atomic_write_json(state_dir / "codex_plr_last_non_printing.json", {
            "schema": "codex.ratrig.plr.non_printing.v1",
            "created_at": utc_now(),
            "reason": reason,
            "print_stats": ps,
        })


def run(args: argparse.Namespace) -> int:
    state_dir = Path(args.state_dir).expanduser()
    gcodes_dir = Path(args.gcodes_dir).expanduser()
    consecutive_errors = 0
    while True:
        try:
            status = moonraker_query(args.moonraker, DEFAULT_OBJECTS, args.timeout)
            snapshot = compact_status(status, gcodes_dir)
            write_snapshot(state_dir, snapshot, args.history_max_bytes)
            if args.once:
                print(json.dumps(snapshot, indent=2, sort_keys=True))
                return 0
            consecutive_errors = 0
        except (urllib.error.URLError, TimeoutError, RuntimeError, OSError, ValueError) as exc:
            consecutive_errors += 1
            error_doc = {
                "schema": "codex.ratrig.plr.error.v1",
                "created_at": utc_now(),
                "error": str(exc),
                "consecutive_errors": consecutive_errors,
            }
            atomic_write_json(state_dir / "codex_plr_error.json", error_doc)
            if args.once:
                print(json.dumps(error_doc, indent=2, sort_keys=True), file=sys.stderr)
                return 1
        time.sleep(args.interval)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--moonraker", default="http://127.0.0.1:7125")
    parser.add_argument("--state-dir", default="~/printer_data/config/codex_plr")
    parser.add_argument("--gcodes-dir", default="~/printer_data/gcodes")
    parser.add_argument("--interval", type=float, default=2.0)
    parser.add_argument("--timeout", type=float, default=4.0)
    parser.add_argument("--history-max-bytes", type=int, default=20_000_000)
    parser.add_argument("--once", action="store_true")
    return parser.parse_args()


if __name__ == "__main__":
    raise SystemExit(run(parse_args()))
