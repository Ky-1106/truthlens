"""Merge several frames.csv files (one per dataset) into one, tagging each row with its domain.

A `domain` column lets training weight datasets equally and lets evaluation report per dataset. `video` ids are prefixed with the
domain so two datasets can never collide.

Usage:  python -m training.merge_frames --inputs celebdf=<a/frames.csv> rtfs=<b/frames.csv> --out <merged.csv>
"""

from __future__ import annotations

import argparse
import csv
from pathlib import Path


def merge(inputs: dict[str, Path], out: Path) -> dict[str, dict[str, int]]:
    stats: dict[str, dict[str, int]] = {}
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["crop", "label", "split", "video", "domain"])
        w.writeheader()
        for domain, path in inputs.items():
            with open(path, newline="", encoding="utf-8") as src:
                for r in csv.DictReader(src):
                    w.writerow({"crop": r["crop"], "label": r["label"], "split": r["split"],
                                "video": f"{domain}:{r['video']}", "domain": domain})
                    key = f"{r['split']}/{'fake' if r['label'] == '1' else 'real'}"
                    stats.setdefault(domain, {}).setdefault(key, 0)
                    stats[domain][key] += 1
    return stats


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--inputs", nargs="+", required=True, help="domain=path pairs")
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    inputs = {}
    for item in args.inputs:
        name, _, path = item.partition("=")
        if not name or not path:
            raise SystemExit(f"bad --inputs item {item!r}; expected domain=path")
        inputs[name] = Path(path)
    for domain, s in merge(inputs, args.out).items():
        print(domain, dict(sorted(s.items())))


if __name__ == "__main__":
    main()
