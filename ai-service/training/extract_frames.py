"""Extract face crops from the videos listed in a manifest.

Uses the SAME sampling (app.media.video) and the SAME face-crop recipe (app.media.faces) as
inference, so training inputs match what the service feeds the model. Frames without a detectable
face are skipped and counted. Crops are stored as PNG (no extra JPEG compression artefacts).

Usage:  python -m training.extract_frames --manifest manifests/celebdf_v2.json \
            --root <Celeb-DF dir> --out crops/celebdf_v2 --frames 8 --workers 4
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import dataclasses
import json
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from app.config import Settings
from app.errors import ServiceError
from app.media.faces import crop_face, get_detector, preprocessing_version

_worker: dict = {}


def _init(face_model: str, frames: int, out: str) -> None:
    _worker["detector"] = get_detector(face_model or None)
    _worker["settings"] = dataclasses.replace(
        Settings.from_env(), video_sample_frames=frames, max_video_seconds=3600)
    _worker["out"] = Path(out)


def process(job: dict) -> dict:
    from app.media.video import sample_video

    video, rel_root = Path(job["abs_path"]), job["path"]
    # The folder is part of the name: datasets such as FaceForensics++ reuse the same file name for every manipulation method,
    # and a name built from the file alone made those videos overwrite each other's crops.
    stem = f"{Path(rel_root).stem}_{hashlib.sha1(rel_root.encode('utf-8')).hexdigest()[:8]}"
    rows, no_face = [], 0
    try:
        sample = sample_video(video, _worker["settings"], time.monotonic() + 600)
    except ServiceError as exc:
        return {"path": rel_root, "rows": [], "no_face": 0, "error": exc.code}
    out_dir = _worker["out"] / job["split"] / ("fake" if job["label"] else "real")
    out_dir.mkdir(parents=True, exist_ok=True)
    for frame in sample.frames:
        crop = crop_face(frame.image, _worker["detector"])
        if crop is None:
            no_face += 1
            continue
        dest = out_dir / f"{stem}_f{frame.index:05d}.png"
        crop.save(dest, format="PNG")
        rows.append({"crop": str(dest), "label": job["label"], "split": job["split"], "video": rel_root})
    return {"path": rel_root, "rows": rows, "no_face": no_face, "error": None}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--manifest", type=Path, required=True)
    ap.add_argument("--root", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--frames", type=int, default=8, help="frames sampled per video")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--face-model", default="", help="optional YuNet ONNX path (default: bundled Haar)")
    ap.add_argument("--limit", type=int, default=0, help="process only the first N videos (smoke tests)")
    args = ap.parse_args()

    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    videos = manifest["videos"][: args.limit or None]
    jobs = [{**v, "abs_path": str(args.root / v["path"])} for v in videos]
    args.out.mkdir(parents=True, exist_ok=True)

    all_rows, errors, no_face, done = [], 0, 0, 0
    with ProcessPoolExecutor(args.workers, initializer=_init,
                             initargs=(args.face_model, args.frames, str(args.out))) as pool:
        for res in pool.map(process, jobs, chunksize=4):
            done += 1
            all_rows += res["rows"]
            no_face += res["no_face"]
            errors += 1 if res["error"] else 0
            if done % 200 == 0:
                print(f"{done}/{len(jobs)} videos, {len(all_rows)} crops", flush=True)

    csv_path = args.out / "frames.csv"
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["crop", "label", "split", "video"])
        w.writeheader()
        w.writerows(all_rows)
    summary = {
        "frames_csv": str(csv_path), "videos_processed": done, "videos_failed": errors,
        "crops": len(all_rows), "frames_without_face": no_face,
        "preprocessing_version": preprocessing_version(get_detector(args.face_model or None)),
        "manifest_sha256": manifest["manifest_sha256"],
    }
    (args.out / "extract_summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
