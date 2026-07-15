#!/usr/bin/env python3
"""Wait for Beacon drift to settle via Moonraker.

This is intentionally small and dependency-free so it can run from Klipper's
gcode_shell_command helper on printers that only have the standard Python
runtime available.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request


def api_request(base_url: str, path: str, payload: dict | None, timeout: float) -> dict:
    url = urllib.parse.urljoin(base_url.rstrip("/") + "/", path.lstrip("/"))
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(url, data=data, method="POST" if payload is not None else "GET")
    request.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(request, timeout=timeout) as response:
        body = json.loads(response.read().decode("utf-8"))
    if "error" in body:
        raise RuntimeError(body["error"])
    return body.get("result", body)


def linear_slope_mm_per_min(samples: list[tuple[float, float]]) -> float:
    if len(samples) < 2:
        return 0.0
    xs = [sample[0] for sample in samples]
    ys = [sample[1] for sample in samples]
    mean_x = sum(xs) / len(xs)
    mean_y = sum(ys) / len(ys)
    denominator = sum((x - mean_x) ** 2 for x in xs)
    if denominator <= 1.0e-12:
        return 0.0
    numerator = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys))
    return (numerator / denominator) * 60.0


def resolve_query(args: argparse.Namespace) -> tuple[str, str]:
    object_name = args.object_name
    query_script = args.query_script
    if args.sensor_name:
        object_name = object_name or f"beacon sensor {args.sensor_name}"
        query_script = query_script or f"BEACON_QUERY SENSOR={args.sensor_name}"
    else:
        object_name = object_name or "beacon"
        query_script = query_script or "BEACON_QUERY"
    return object_name, query_script


def query_sample(
    base_url: str,
    object_name: str,
    query_script: str,
    timeout: float,
) -> dict:
    api_request(base_url, "/printer/gcode/script", {"script": query_script}, timeout)
    result = api_request(
        base_url,
        "/printer/objects/query",
        {"objects": {object_name: ["last_sample"]}},
        timeout,
    )
    status = result.get("status", {})
    obj = status.get(object_name, {})
    sample = obj.get("last_sample")
    if not sample:
        raise RuntimeError(f"Moonraker returned no last_sample for {object_name!r}")
    return sample


def main() -> int:
    parser = argparse.ArgumentParser(description="Wait for Beacon drift to settle.")
    parser.add_argument("--url", default="http://127.0.0.1:7125", help="Moonraker base URL")
    parser.add_argument("--sensor-name", default="", help="Beacon sensor suffix, for example t1")
    parser.add_argument("--object-name", default="", help="Moonraker object name override")
    parser.add_argument("--query-script", default="", help="G-code query override")
    parser.add_argument("--label", default="beacon", help="Human-readable label in console output")
    parser.add_argument("--max-minutes", type=float, default=5.0)
    parser.add_argument("--poll-seconds", type=float, default=2.0)
    parser.add_argument("--window-samples", type=int, default=4)
    parser.add_argument("--stable-windows", type=int, default=2)
    parser.add_argument("--slope-threshold-mm-per-minute", type=float, default=0.005)
    parser.add_argument("--span-threshold-mm", type=float, default=0.010)
    parser.add_argument("--request-timeout", type=float, default=10.0)
    parser.add_argument(
        "--soft-fail",
        action="store_true",
        help="Exit zero if max wait is reached without a stable window.",
    )
    args = parser.parse_args()

    object_name, query_script = resolve_query(args)
    poll_seconds = max(args.poll_seconds, 0.5)
    max_wait_seconds = max(args.max_minutes, 0.0) * 60.0
    window_samples = max(args.window_samples, 2)
    stable_windows_required = max(args.stable_windows, 1)

    start = time.monotonic()
    stable_windows = 0
    samples: list[tuple[float, float]] = []

    print(
        "AHS Beacon settle start:"
        f" label={args.label}"
        f" object={object_name}"
        f" script={query_script}"
        f" max_wait={args.max_minutes:.2f}min"
        f" slope<={args.slope_threshold_mm_per_minute:.5f}mm/min"
        f" span<={args.span_threshold_mm:.5f}mm",
        flush=True,
    )

    while True:
        elapsed = time.monotonic() - start
        if elapsed > max_wait_seconds:
            print(
                "AHS Beacon settle max wait reached:"
                f" label={args.label}"
                f" stable_windows={stable_windows}/{stable_windows_required}"
                f" elapsed={elapsed / 60.0:.2f}min",
                flush=True,
            )
            return 0 if args.soft_fail else 1

        try:
            sample = query_sample(args.url, object_name, query_script, args.request_timeout)
        except (RuntimeError, urllib.error.URLError, urllib.error.HTTPError) as exc:
            print(f"AHS Beacon settle error: {exc}", flush=True)
            return 2

        dist = sample.get("dist")
        sample_time = sample.get("time")
        if dist is None:
            print("AHS Beacon settle: sample had no modeled distance, retrying...", flush=True)
            time.sleep(poll_seconds)
            continue

        event_time = float(sample_time) if isinstance(sample_time, (int, float)) else time.monotonic()
        samples.append((event_time, float(dist)))
        samples = samples[-window_samples:]

        if len(samples) < window_samples:
            print(
                "AHS Beacon settle sample:"
                f" label={args.label}"
                f" dist={float(dist):.5f}mm"
                f" window={len(samples)}/{window_samples}",
                flush=True,
            )
            time.sleep(poll_seconds)
            continue

        slope = linear_slope_mm_per_min(samples)
        distances = [entry[1] for entry in samples]
        span = max(distances) - min(distances)
        stable = abs(slope) <= args.slope_threshold_mm_per_minute and span <= args.span_threshold_mm
        stable_windows = stable_windows + 1 if stable else 0

        print(
            "AHS Beacon settle sample:"
            f" label={args.label}"
            f" dist={float(dist):.5f}mm"
            f" slope={slope:.5f}mm/min"
            f" span={span:.5f}mm"
            f" stable={stable}"
            f" stable_windows={stable_windows}/{stable_windows_required}",
            flush=True,
        )

        if stable_windows >= stable_windows_required:
            print(
                "AHS Beacon settle complete:"
                f" label={args.label}"
                f" elapsed={elapsed / 60.0:.2f}min"
                f" slope={slope:.5f}mm/min"
                f" span={span:.5f}mm",
                flush=True,
            )
            return 0

        time.sleep(poll_seconds)


if __name__ == "__main__":
    sys.exit(main())
