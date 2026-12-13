"""Which verdict should a flagged paste get? Compares policies on the paste_eval test images (people never used for training).

For every test image the deep model's verdict, the rule-based seam flag and the learned PasteNet score are computed once; the policies are then
applied to those numbers. A: flagged paste lifts the verdict one step (REAL -> INCONCLUSIVE -> MANIPULATED), the current behaviour.
B(t): as A, but a learned score of at least t makes the verdict MANIPULATED_LIKE directly.

Usage:  python -m training.paste_policy
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from app.forensics import seam
from app.forensics.paste_net import crop_box, crop_to, load_detector
from app.media.faces import HaarFaceDetector, crop_from_box, largest_face
from app.media.preprocess import preprocess_image
from app.models.hybrid_model import HybridModel
from training.paste_eval import OUT, load_rows

TIERS = ["real", "real_jpeg", "hard", "feathered", "colour_matched", "poisson", "varied", "seamless", "ai_swap"]
THRESHOLDS = [0.5, 0.7, 0.9, 0.97, 0.99]


def verdict_after(deep: str, flagged: bool, learned: float, strict: float | None) -> str:
    if strict is not None and learned >= strict:
        return "MANIPULATED_LIKE"
    if flagged and deep == "REAL_LIKE":
        return "INCONCLUSIVE"
    if flagged and deep == "INCONCLUSIVE":
        return "MANIPULATED_LIKE"
    return deep


def main() -> None:
    det = HaarFaceDetector()
    model = HybridModel(Path(os.environ.get("AI_MODEL_DIR", str(Path(__file__).resolve().parents[1] / "models_v2"))))
    learned_det = load_detector(model.device)
    assert learned_det is not None, "train PasteNet first"
    rows = [r for r in load_rows() if r["split"] == "test" and r["tier"] in TIERS]
    data = {t: [] for t in TIERS}
    for r in rows:
        img = Image.open(r["path"]).convert("RGB")
        box = largest_face(img, det)
        if box is None:
            continue
        crop = crop_from_box(img, box)
        p = float(model.predict(np.stack([preprocess_image(crop, center_crop=False)]))[0])
        deep = model.calibration.classify(p)
        rule = seam.analyse_seam(img, box, with_map=False)
        arr = np.asarray(img)
        left, top, side = crop_box((int(box.x), int(box.y), int(box.w), int(box.h)), arr.shape)
        learned = float(learned_det.predict([crop_to(arr, left, top, side)])[0][0])
        data[r["tier"]].append((deep, bool(rule.flagged), learned))
    out = {}
    print(f"{'policy':14s} " + " ".join(f"{t[:9]:>9s}" for t in TIERS), "  (share rated MANIPULATED-LIKE; real rows: lower is better)")
    for name, strict in [("A current", None)] + [(f"B t={t}", t) for t in THRESHOLDS]:
        row = {}
        for t in TIERS:
            items = data[t]
            flags = [verdict_after(d, f or l >= learned_det.threshold, l, strict) for d, f, l in items]
            row[t] = {"manipulated_like": flags.count("MANIPULATED_LIKE") / len(flags), "not_real_like": 1 - flags.count("REAL_LIKE") / len(flags), "n": len(flags)}
        out[name] = row
        print(f"{name:14s} " + " ".join(f"{row[t]['manipulated_like']:9.2f}" for t in TIERS))
    (OUT / "paste_policy.json").write_text(json.dumps(out, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
