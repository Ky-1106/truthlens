"""Celeb-DF (v2) manifest with an IDENTITY-LEVEL, leakage-free split (PRD section 7.2).

Folder layout of the official archive::

    Celeb-real/        idN_XXXX.mp4            real videos of celebrity N
    Celeb-synthesis/   idN_idM_XXXX.mp4        DeepFake videos involving identities N and M
    YouTube-real/      NNNNN.mp4               real videos of other people, no identity label
    List_of_testing_videos.txt                 official test list (recorded, not used for our split)

Split rule: celebrity identities are shuffled (fixed seed) and partitioned 70/15/15. A video is kept
only if EVERY identity it involves is in the same split, so no person (as target or as face donor)
appears in two splits. Videos that straddle splits are dropped and counted. YouTube-real videos have no
identity label, so each is its own group and is split at source-video level.

Usage:  python -m training.celebdf --root <extracted Celeb-DF-v2 dir> --out manifests/celebdf_v2.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
from pathlib import Path

REAL_RE = re.compile(r"^(id\d+)_\d+\.mp4$", re.IGNORECASE)
FAKE_RE = re.compile(r"^(id\d+)_(id\d+)_\d+\.mp4$", re.IGNORECASE)
YT_RE = re.compile(r"^\d+\.mp4$", re.IGNORECASE)
SPLITS = ("train", "val", "test")


def discover(root: Path) -> list[dict]:
    """List every video with its label (1 = manipulated) and the identities it involves."""
    videos: list[dict] = []
    for folder, label in (("Celeb-real", 0), ("Celeb-synthesis", 1), ("YouTube-real", 0)):
        d = root / folder
        if not d.is_dir():
            continue
        for p in sorted(d.glob("*.mp4")):
            name = p.name
            if folder == "Celeb-synthesis":
                m = FAKE_RE.match(name)
                ids = sorted({m.group(1).lower(), m.group(2).lower()}) if m else None
            elif folder == "Celeb-real":
                m = REAL_RE.match(name)
                ids = [m.group(1).lower()] if m else None
            else:
                ids = [f"yt:{p.stem}"] if YT_RE.match(name) else None
            if ids is None:
                continue  # unexpected file name: ignore rather than guess
            videos.append({"path": f"{folder}/{name}", "label": label, "identities": ids, "group": folder})
    return videos


def assign_identity_splits(identities: list[str], seed: int, ratios=(0.70, 0.15, 0.15)) -> dict[str, str]:
    ids = sorted(identities)
    random.Random(seed).shuffle(ids)
    n = len(ids)
    n_train, n_val = round(n * ratios[0]), round(n * ratios[1])
    out: dict[str, str] = {}
    for i, ident in enumerate(ids):
        out[ident] = "train" if i < n_train else "val" if i < n_train + n_val else "test"
    return out


def build_manifest(root: Path, seed: int = 42, ratios=(0.70, 0.15, 0.15)) -> dict:
    videos = discover(root)
    if not videos:
        raise SystemExit(f"No Celeb-DF videos found under {root}")

    celeb_ids = sorted({i for v in videos for i in v["identities"] if not i.startswith("yt:")})
    yt_ids = sorted({i for v in videos for i in v["identities"] if i.startswith("yt:")})
    split_of = assign_identity_splits(celeb_ids, seed, ratios)
    split_of.update(assign_identity_splits(yt_ids, seed + 1, ratios))  # separate shuffle: source-video level

    kept, dropped = [], 0
    for v in videos:
        splits = {split_of[i] for i in v["identities"]}
        if len(splits) == 1:
            kept.append({**v, "split": splits.pop()})
        else:
            dropped += 1

    # Leakage self-check: no identity may appear in more than one split.
    seen: dict[str, str] = {}
    for v in kept:
        for ident in v["identities"]:
            assert seen.setdefault(ident, v["split"]) == v["split"], f"leak: {ident}"

    counts = {s: {"real": 0, "fake": 0} for s in SPLITS}
    for v in kept:
        counts[v["split"]]["fake" if v["label"] else "real"] += 1

    digest = hashlib.sha256(json.dumps([(v["path"], v["split"]) for v in kept]).encode()).hexdigest()
    return {
        "dataset": "Celeb-DF-v2",
        "algorithm": "identity-disjoint split; videos spanning splits dropped",
        "seed": seed,
        "ratios": list(ratios),
        "celebrity_identities": len(celeb_ids),
        "videos_found": len(videos),
        "videos_dropped_cross_split": dropped,
        "counts": counts,
        "manifest_sha256": digest,
        "videos": kept,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", type=Path, required=True, help="directory containing Celeb-real/, Celeb-synthesis/, ...")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()
    manifest = build_manifest(args.root, args.seed)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in manifest.items() if k != "videos"}, indent=1))


if __name__ == "__main__":
    main()
