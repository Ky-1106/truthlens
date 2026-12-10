"""Manifest for the FaceForensics++ videos that were downloaded (c23 compression), with the dataset's OFFICIAL splits and whole manipulation
methods held out for testing.

FaceForensics++ (Rössler et al., ICCV 2019): 1,000 real YouTube videos; each real video has fakes made with Deepfakes, Face2Face, FaceSwap,
NeuralTextures and FaceShifter. A fake file is named ``<target>_<source>``. The official splits assign video-id PAIRS to train / val / test
(720 / 140 / 140 videos), so both videos of a pair, the fakes made from them and their reals always stay in one split.

Held-out methods (default NeuralTextures and FaceShifter, both unlike the face swaps seen in training) appear in the TEST split only. They are
removed from train and validation even for ids that belong to those splits, so test results say how the detector handles a method it never saw.

Only files that exist on disk are listed, so a partial download (the first N files of each set) works. The same manifest format as
training/deepspeak.py is produced, so training/extract_frames.py, training/merge_frames.py and training/deepspeak_eval.py can be reused.

Residual risk: FaceForensics++ has no person labels; the same celebrity can appear in several different YouTube videos in different splits.

Usage:  python -m training.faceforensics --root <datasets>/faceforensics/ff --splits <datasets>/faceforensics/splits \\
            --holdout-methods NeuralTextures FaceShifter --out <datasets>/faceforensics/ffpp_manifest.json
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from training import deepspeak

METHODS = ["Deepfakes", "Face2Face", "FaceSwap", "NeuralTextures", "FaceShifter"]
COMPRESSION = "c23"


def load_splits(splits_dir: Path) -> dict[str, str]:
    """video id -> split, from the official train.json / val.json / test.json (each a list of [id, id] pairs)."""
    out: dict[str, str] = {}
    for split in ("train", "val", "test"):
        for pair in json.loads((splits_dir / f"{split}.json").read_text(encoding="utf-8")):
            for vid in pair:
                if out.setdefault(vid, split) != split:
                    raise SystemExit(f"video id {vid} appears in two official splits")
    return out


def collect(root: Path, id_split: dict[str, str]) -> list[dict]:
    rows: list[dict] = []
    real_dir = root / "original_sequences" / "youtube" / COMPRESSION / "videos"
    for f in sorted(real_dir.glob("*.mp4")):
        ident = f.stem
        if ident in id_split:
            rows.append({"path": f.relative_to(root).as_posix(), "label": 0, "engine": "real", "identities": [ident], "split": id_split[ident]})
    for method in METHODS:
        for f in sorted((root / "manipulated_sequences" / method / COMPRESSION / "videos").glob("*.mp4")):
            parts = f.stem.split("_")
            if len(parts) != 2 or not all(p in id_split for p in parts):
                continue
            splits = {id_split[p] for p in parts}
            if len(splits) != 1:  # a fake whose two videos are in different official splits cannot be used without leakage
                continue
            rows.append({"path": f.relative_to(root).as_posix(), "label": 1, "engine": method.lower(), "identities": parts, "split": splits.pop()})
    return rows


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", type=Path, required=True, help="folder that contains original_sequences/ and manipulated_sequences/")
    ap.add_argument("--splits", type=Path, required=True, help="folder with the official train.json, val.json, test.json")
    ap.add_argument("--holdout-methods", nargs="+", default=["NeuralTextures", "FaceShifter"])
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()

    rows = collect(args.root, load_splits(args.splits))
    if not rows:
        raise SystemExit(f"no c23 videos found under {args.root}")
    manifest = deepspeak.build(rows, [m.lower() for m in args.holdout_methods], 0, 0, dataset_name="FaceForensics++ c23 subset")
    manifest["official_splits"] = True
    manifest["identity_safe"] = False  # video ids, not people: see the module docstring
    args.out.write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in manifest.items() if k != "videos"}, indent=1))


if __name__ == "__main__":
    main()
