"""Leak-aware training subset of RTFS-10K (key0303/rtfs-10k, CC BY-SA 4.0) for the second training run.

Leakage controls (the 96-pair stress set must stay completely unseen):
  * Every clip that shares a YouTube video id with any stress-test clip is excluded.
  * Source photos used by stress-test fakes are excluded from all splits.
  * YouTube video ids (not clips) are assigned to train / val / test, so one scene or person never spans splits.
  * Source photos are assigned to splits too, and a fake is used only when its photo is in the same split as its target clip.
Known residual risk: identities inside the 2,000 source photos are not labelled, so the same person could appear in two photos of
different splits.

Output uses the same manifest format as training/celebdf.py, so training/extract_frames.py can consume it:
  {"videos": [{"path": "<dir>/<file>", "label": 0|1, "split": ..., "generator": ..., "group": <youtube id>}], "manifest_sha256": ...}

Usage:  python -m training.rtfs --meta <stress-rtfs>/meta --stress-manifest <stress-rtfs>/stress_manifest.json \
            --targets 600 --out <stress-rtfs>/rtfs_train_manifest.json
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import random
from collections import defaultdict
from pathlib import Path

SPLITS = ("train", "val", "test")
RATIOS = (0.70, 0.15, 0.15)


def read(path: Path) -> list[dict]:
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def assign(keys: list[str], seed: int) -> dict[str, str]:
    keys = sorted(keys)
    random.Random(seed).shuffle(keys)
    n = len(keys)
    a, b = round(n * RATIOS[0]), round(n * (RATIOS[0] + RATIOS[1]))
    return {k: ("train" if i < a else "val" if i < b else "test") for i, k in enumerate(keys)}


def build(meta: Path, stress_manifest: Path, targets: int, seed: int = 11) -> dict:
    videos = {r["filename"]: r for r in read(meta / "videos.csv")}
    fakes = [r for g in ("inswapper", "uniface") for r in read(meta / f"{g}.csv") if r["success"] == "True" and r["video"] in videos]
    fake_photo = {r["filename"]: r["photo"] for r in fakes}

    stress = json.loads(stress_manifest.read_text(encoding="utf-8"))["items"]
    stress_targets = {i["target"] for i in stress}
    stress_yt = {videos[t]["id"] for t in stress_targets}
    stress_photos = {fake_photo[i["fake"].split("/")[1]] for i in stress if i["fake"].split("/")[1] in fake_photo}

    yt_ids = sorted({v["id"] for v in videos.values() if v["id"] not in stress_yt})
    photos = sorted({r["photo"] for r in fakes} - stress_photos)
    yt_split, photo_split = assign(yt_ids, seed), assign(photos, seed + 1)

    by_target: dict[str, dict[str, list[dict]]] = defaultdict(lambda: defaultdict(list))
    for r in fakes:
        by_target[r["video"]][r["generator"]].append(r)

    quota = {"train": round(targets * RATIOS[0]), "val": round(targets * RATIOS[1])}
    quota["test"] = targets - quota["train"] - quota["val"]
    rng = random.Random(seed + 2)
    out, counts = [], {s: {"real": 0, "fake": 0} for s in SPLITS}
    for split in SPLITS:
        clips = sorted(f for f, v in videos.items() if v["id"] in yt_split and yt_split[v["id"]] == split)
        rng.shuffle(clips)
        taken = 0
        for clip in clips:
            if taken >= quota[split]:
                break
            chosen = []
            for gen in ("inswapper", "uniface"):
                ok = [r for r in by_target[clip][gen] if photo_split.get(r["photo"]) == split]
                if ok:
                    chosen.append(rng.choice(ok))
            if not chosen:
                continue  # a real clip is only useful here if at least one split-consistent fake exists
            gid = videos[clip]["id"]
            out.append({"path": f"original_videos/{clip}", "label": 0, "split": split, "generator": "real", "group": gid})
            counts[split]["real"] += 1
            for r in chosen:
                out.append({"path": f"{r['generator']}/{r['filename']}", "label": 1, "split": split, "generator": r["generator"], "group": gid})
                counts[split]["fake"] += 1
            taken += 1

    # self-check: no YouTube id and no photo in two splits, nothing from the stress set
    seen_yt: dict[str, str] = {}
    for v in out:
        assert seen_yt.setdefault(v["group"], v["split"]) == v["split"], "youtube id leak"
        assert v["group"] not in stress_yt, "stress clip leaked"
    digest = hashlib.sha256(json.dumps([(v["path"], v["split"]) for v in out]).encode()).hexdigest()
    return {"dataset": "RTFS-10K subset", "license": "CC BY-SA 4.0", "seed": seed, "target_clips": targets,
            "excluded_stress_youtube_ids": len(stress_yt), "excluded_stress_photos": len(stress_photos),
            "counts": counts, "manifest_sha256": digest, "videos": out}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--meta", type=Path, required=True)
    ap.add_argument("--stress-manifest", type=Path, required=True)
    ap.add_argument("--targets", type=int, default=600)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    m = build(args.meta, args.stress_manifest, args.targets)
    args.out.write_text(json.dumps(m, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in m.items() if k != "videos"}, indent=1))


if __name__ == "__main__":
    main()
