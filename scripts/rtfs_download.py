"""Parallel, resumable, size-verified download of the files listed in a manifest from the RTFS-10K Hugging Face repo.

Only public files of key0303/rtfs-10k (CC BY-SA 4.0) are fetched. Each file is checked against the server's Content-Length and
an MP4 signature. Re-running skips files that are already complete.

Usage:  python scripts/rtfs_download.py --manifest <rtfs_train_manifest.json> --out <videos dir> [--cap-gb 4] [--sizes-only]
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

BASE = "https://huggingface.co/datasets/key0303/rtfs-10k/resolve/main/"


def head(rel: str) -> int:
    for _ in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(BASE + rel, method="HEAD"), timeout=30) as r:
                return int(r.headers.get("Content-Length", 0))
        except Exception:
            time.sleep(1)
    return -1


def fetch(job: tuple[str, int, Path]) -> tuple[str, bool]:
    rel, size, dest = job
    if dest.exists() and dest.stat().st_size == size:
        return rel, True
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".part")
    for _ in range(4):
        try:
            with urllib.request.urlopen(BASE + rel, timeout=60) as r, open(tmp, "wb") as f:
                while chunk := r.read(1 << 20):
                    f.write(chunk)
            if tmp.stat().st_size == size and open(tmp, "rb").read(12)[4:8] == b"ftyp":
                tmp.replace(dest)
                return rel, True
        except Exception:
            time.sleep(2)
    return rel, False


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--manifest", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--cap-gb", type=float, default=4.0)
    ap.add_argument("--threads", type=int, default=6)
    ap.add_argument("--sizes-only", action="store_true")
    args = ap.parse_args()

    paths = [v["path"] for v in json.loads(args.manifest.read_text(encoding="utf-8"))["videos"]]
    with ThreadPoolExecutor(args.threads) as pool:
        sizes = list(pool.map(head, paths))
    bad = [p for p, s in zip(paths, sizes) if s <= 0]
    total = sum(s for s in sizes if s > 0)
    print(f"files: {len(paths)} | unreachable: {len(bad)} | total: {total/1e9:.2f} GB", flush=True)
    if bad:
        print("unreachable examples:", bad[:3])
        return 2
    if total > args.cap_gb * 1e9:
        print(f"ABORT: {total/1e9:.2f} GB exceeds the approved cap of {args.cap_gb} GB")
        return 3
    if args.sizes_only:
        return 0

    jobs = [(p, s, args.out / p.split("/")[0] / p.split("/")[1]) for p, s in zip(paths, sizes)]
    done, failed, t0 = 0, [], time.time()
    with ThreadPoolExecutor(args.threads) as pool:
        for rel, ok in pool.map(fetch, jobs):
            done += 1
            if not ok:
                failed.append(rel)
            if done % 100 == 0:
                print(f"{done}/{len(jobs)} files, {time.time()-t0:.0f}s", flush=True)
    print(f"finished: {len(jobs)-len(failed)} ok, {len(failed)} failed", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
