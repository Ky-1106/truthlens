"""End-to-end latency benchmark for a RUNNING TruthLens stack (standard library only).

Measures wall-clock time from upload to COMPLETED (including queueing, inference and storing results) for each sample, several
runs each, then a small concurrency test. Everything it creates is deleted. Results depend on the hardware: record it with them.

Usage: python scripts/benchmark.py --image a.png --video b.mp4 --pdf c.pdf [--runs 5] [--concurrency 3] [--json out.json]
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from smoke_test import Client  # noqa: E402


def one_run(c: Client, content: bytes, name: str, ctype: str) -> tuple[float, str]:
    t0 = time.perf_counter()
    status, _, raw = c.upload(content, name, ctype)
    if status != 201:
        return time.perf_counter() - t0, f"HTTP {status}"
    data = json.loads(raw)
    aid = data["analysisId"]
    try:
        deadline = time.time() + 300
        while data["status"] in ("QUEUED", "PROCESSING") and time.time() < deadline:
            time.sleep(0.25)
            s, _, raw = c.request("GET", f"/api/v1/analyses/{aid}")
            if s != 200:
                return time.perf_counter() - t0, f"HTTP {s}"
            data = json.loads(raw)
        return time.perf_counter() - t0, data["status"]
    finally:
        c.request("DELETE", f"/api/v1/analyses/{aid}")


def pct(values: list[float], q: float) -> float:
    s = sorted(values)
    return s[min(len(s) - 1, int(round(q * (len(s) - 1))))]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://localhost:8081")
    ap.add_argument("--image")
    ap.add_argument("--video")
    ap.add_argument("--pdf")
    ap.add_argument("--runs", type=int, default=5)
    ap.add_argument("--concurrency", type=int, default=3)
    ap.add_argument("--json")
    args = ap.parse_args()
    c = Client(args.base)

    samples = []
    for label, path, ctype in (("image", args.image, "image/png"), ("video", args.video, "video/mp4"), ("pdf", args.pdf, "application/pdf")):
        if path:
            p = Path(path)
            samples.append((label, p.read_bytes(), p.name, ctype, p.stat().st_size))
    report: dict = {"runs": args.runs, "samples": {}}

    for label, content, name, ctype, size in samples:
        one_run(c, content, name, ctype)  # warm-up, not counted
        times, states = [], []
        for _ in range(args.runs):
            t, st = one_run(c, content, name, ctype)
            times.append(t)
            states.append(st)
        ok = all(s == "COMPLETED" for s in states)
        report["samples"][label] = {"size_kb": round(size / 1024), "median_s": round(statistics.median(times), 2),
                                    "p95_s": round(pct(times, 0.95), 2), "min_s": round(min(times), 2), "max_s": round(max(times), 2),
                                    "all_completed": ok}
        print(f"{label:6s} {size / 1024:8.0f} KB  median {statistics.median(times):6.2f}s  p95 {pct(times, 0.95):6.2f}s  "
              f"min {min(times):6.2f}s  max {max(times):6.2f}s  completed {states.count('COMPLETED')}/{len(states)}")

    if samples:
        label, content, name, ctype, _ = samples[0]
        n = args.concurrency
        t0 = time.perf_counter()
        with ThreadPoolExecutor(max_workers=n) as pool:
            out = list(pool.map(lambda _: one_run(c, content, name, ctype), range(n * 2)))
        wall = time.perf_counter() - t0
        done = sum(1 for _, st in out if st == "COMPLETED")
        report["concurrency"] = {"sample": label, "parallel": n, "jobs": n * 2, "completed": done, "wall_s": round(wall, 2),
                                 "slowest_s": round(max(t for t, _ in out), 2)}
        print(f"concurrency: {n * 2} {label} jobs, {n} at a time: {done} completed, wall {wall:.1f}s, slowest {max(t for t, _ in out):.1f}s")

    if args.json:
        Path(args.json).write_text(json.dumps(report, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
