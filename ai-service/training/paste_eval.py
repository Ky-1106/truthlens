"""Pasted-face test set, fitting of the seam model, and evaluation (baseline vs seam analysis).

Real frames come from the Celeb-DF v2 and RTFS-10K "real" videos, split by the existing identity/source-disjoint splits
(train / val / test). Pasted faces are made by pasting the face of one person onto the head of ANOTHER person in the same split:
  hard            ellipse cut-out, no feathering, no colour matching
  feathered       soft edge, no colour matching
  colour_matched  soft edge + the pasted face is colour matched to the target face (Reinhard)
  poisson         Poisson (seamless) blending, NEVER used for fitting: it tests generalisation to a better paste
Extra controls: ``real_jpeg`` (real frames re-compressed) and ``ai_swap`` (RTFS face-swap videos, test split, not pasted).
Fitting uses only train (model) and val (threshold); every reported number is on the test split.

Usage:  python -m training.paste_eval build|varied|fit|eval|all
"""

from __future__ import annotations

import csv
import json
import random
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score

from app.forensics import seam
from app.media.faces import HaarFaceDetector, largest_face

DATA = Path(__import__("os").environ.get("TRUTHLENS_DATA", str(Path(__file__).resolve().parents[3] / "datasets")))
OUT = DATA / "pasted"
SOURCES = [("celeb", DATA / "celeb-df-v2" / "crops" / "frames.csv", DATA / "celeb-df-v2" / "extracted"),
           ("rtfs", DATA / "stress-rtfs" / "crops" / "frames.csv", DATA / "stress-rtfs" / "videos")]
LIMITS = {"train": 150, "val": 80, "test": 200}  # real target frames per split and source
FIT_TIERS = ["hard", "feathered", "colour_matched"]
TIERS = FIT_TIERS + ["poisson"]
TEST_ONLY = ["varied", "seamless"]
det = HaarFaceDetector()


def identity(rel: str) -> str:
    name = Path(rel).stem
    return name.split("_")[0] if rel.startswith("Celeb-real") else rel


def grab(path: Path):
    cap = cv2.VideoCapture(str(path))
    cap.set(cv2.CAP_PROP_POS_FRAMES, int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) // 2)
    ok, frame = cap.read()
    cap.release()
    return frame if ok else None


def box_of(bgr):
    b = largest_face(Image.fromarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)), det)
    return None if b is None or min(b.w, b.h) < 90 else (int(b.x), int(b.y), int(b.w), int(b.h))


def reinhard(patch, ref):
    p, r = cv2.cvtColor(patch, cv2.COLOR_BGR2LAB).astype(np.float32), cv2.cvtColor(ref, cv2.COLOR_BGR2LAB).astype(np.float32)
    out = (p - p.mean((0, 1))) / (p.std((0, 1)) + 1e-3) * r.std((0, 1)) + r.mean((0, 1))
    return cv2.cvtColor(np.clip(out, 0, 255).astype(np.uint8), cv2.COLOR_LAB2BGR)


def paste(donor, dbox, target, tbox, tier):
    dx, dy, dw, dh = dbox
    tx, ty, tw, th = tbox
    patch = cv2.resize(donor[dy:dy + dh, dx:dx + dw], (tw, th))
    if tier == "colour_matched":
        patch = reinhard(patch, target[ty:ty + th, tx:tx + tw])
    mask = np.zeros((th, tw), np.uint8)
    cv2.ellipse(mask, (tw // 2, th // 2), (int(tw * 0.46), int(th * 0.5)), 0, 0, 360, 255, -1)
    out = target.copy()
    if tier == "poisson":
        return cv2.seamlessClone(patch, out, mask, (tx + tw // 2, ty + th // 2), cv2.NORMAL_CLONE)
    m = mask.astype(np.float32) / 255
    if tier != "hard":
        m = cv2.GaussianBlur(m, (9, 9), 0)
    roi = out[ty:ty + th, tx:tx + tw].astype(np.float32)
    out[ty:ty + th, tx:tx + tw] = (patch * m[..., None] + roi * (1 - m[..., None])).astype(np.uint8)
    return out


def build() -> None:
    random.seed(5)
    rows = []

    def save(img, split, tier, name, label, extra=""):
        d = OUT / split / tier
        d.mkdir(parents=True, exist_ok=True)
        path = d / f"{name}.jpg"
        cv2.imwrite(str(path), img, [cv2.IMWRITE_JPEG_QUALITY, 95 if tier != "real_jpeg" else 55])
        rows.append({"path": str(path), "split": split, "tier": tier, "label": label, "info": extra})

    for src, csv_path, root in SOURCES:
        vids = {}
        for r in csv.DictReader(open(csv_path, encoding="utf-8")):
            vids.setdefault((r["split"], int(r["label"])), set()).add(r["video"])
        for split, limit in LIMITS.items():
            reals = sorted(vids.get((split, 0), []))
            random.shuffle(reals)
            frames = []
            for rel in reals:
                if len(frames) >= limit:
                    break
                f = grab(root / rel)
                b = box_of(f) if f is not None else None
                if b:
                    frames.append((rel, f, b))
            for i, (rel, f, b) in enumerate(frames):
                save(f, split, "real", f"{src}_{i}", 0, rel)
                if split == "test" or i % 2 == 0:
                    save(f, split, "real_jpeg", f"{src}_{i}", 0, rel)
                others = [x for x in frames if identity(x[0]) != identity(rel)]
                dn, dframe, dbox = random.choice(others)
                for tier in TIERS:
                    save(paste(dframe, dbox, f, b, tier), split, tier, f"{src}_{i}", 1, f"{dn} -> {rel}")
            if split == "test":  # AI face swaps, for information only
                fakes = sorted(vids.get((split, 1), []))
                random.shuffle(fakes)
                n = 0
                for rel in fakes:
                    if n >= 60:
                        break
                    f = grab(root / rel)
                    if f is not None and box_of(f):
                        save(f, split, "ai_swap", f"{src}_{n}", 1, rel)
                        n += 1
    with open(OUT / "manifest.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["path", "split", "tier", "label", "info"])
        w.writeheader()
        w.writerows(rows)
    counts = {}
    for r in rows:
        counts[(r["split"], r["tier"])] = counts.get((r["split"], r["tier"]), 0) + 1
    print(json.dumps({f"{k[0]}/{k[1]}": v for k, v in sorted(counts.items())}, indent=1))


def add_varied() -> None:
    """Second, independent paste generator (test split only): random mask shape, offset, scale, rotation, then JPEG q70.
    Tests whether the seam model learned pastes in general or only the generator it was fitted on."""
    random.seed(77)
    rows = [r for r in load_rows() if r["tier"] != "varied"]
    reals = [r for r in rows if r["split"] == "test" and r["tier"] == "real"]
    cache = {}
    for r in reals:
        img = cv2.imread(r["path"])
        b = box_of(img)
        if b:
            cache[r["path"]] = (img, b, r["info"])
    keys = list(cache)
    d = OUT / "test" / "varied"
    d.mkdir(parents=True, exist_ok=True)
    for i, k in enumerate(keys):
        target, tb, rel = cache[k]
        donors = [x for x in keys if identity(cache[x][2]) != identity(rel)]
        donor, db, _ = cache[random.choice(donors)]
        dx, dy, dw, dh = db
        tx, ty, tw, th = tb
        sc, rot = random.uniform(0.9, 1.1), random.uniform(-8, 8)
        ax, ay = random.uniform(0.40, 0.55), random.uniform(0.44, 0.58)
        patch = cv2.resize(donor[dy:dy + dh, dx:dx + dw], (int(tw * sc), int(th * sc)))
        ph, pw = patch.shape[:2]
        mask = np.zeros((ph, pw), np.float32)
        cv2.ellipse(mask, (pw // 2, ph // 2), (int(pw * ax), int(ph * ay)), rot, 0, 360, 1.0, -1)
        mask = cv2.GaussianBlur(mask, (0, 0), random.uniform(1, 6))
        ox, oy = tx + tw // 2 - pw // 2 + random.randint(-6, 6), ty + th // 2 - ph // 2 + random.randint(-6, 6)
        out = target.copy()
        y0, x0 = max(oy, 0), max(ox, 0)
        y1, x1 = min(oy + ph, out.shape[0]), min(ox + pw, out.shape[1])
        pa, ma = patch[y0 - oy:y1 - oy, x0 - ox:x1 - ox], mask[y0 - oy:y1 - oy, x0 - ox:x1 - ox, None]
        out[y0:y1, x0:x1] = (pa * ma + out[y0:y1, x0:x1] * (1 - ma)).astype(np.uint8)
        path = d / f"varied_{i}.jpg"
        cv2.imwrite(str(path), out, [cv2.IMWRITE_JPEG_QUALITY, 70])
        rows.append({"path": str(path), "split": "test", "tier": "varied", "label": 1, "info": rel})
    with open(OUT / "manifest.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["path", "split", "tier", "label", "info"])
        w.writeheader()
        w.writerows(rows)
    print("varied pastes:", len(keys))


def add_seamless() -> None:
    """Seamless tier (test split only): eye-aligned, colour-harmonised, Poisson-blended pastes from training/paste_gen.py."""
    from training.paste_gen import pick_donor, pose_signature, seamless_paste
    rng = random.Random(123)
    rows = [r for r in load_rows() if r["tier"] != "seamless"]
    cache = []
    for r in [x for x in rows if x["split"] == "test" and x["tier"] == "real"]:
        img = cv2.imread(r["path"])
        b = box_of(img)
        if b:
            cache.append((pose_signature(img, b), (img, b, r["info"])))
    d = OUT / "test" / "seamless"
    d.mkdir(parents=True, exist_ok=True)
    for i, (sig, (target, tb, rel)) in enumerate(cache):
        others = [c for c in cache if identity(c[1][2]) != identity(rel)]
        donor, db, _ = pick_donor(sig, others, rng)
        out, _ = seamless_paste(donor, db, target, tb, rng)
        path = d / f"seamless_{i}.jpg"
        cv2.imwrite(str(path), out, [cv2.IMWRITE_JPEG_QUALITY, 95])
        rows.append({"path": str(path), "split": "test", "tier": "seamless", "label": 1, "info": rel})
    with open(OUT / "manifest.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["path", "split", "tier", "label", "info"])
        w.writeheader()
        w.writerows(rows)
    print("seamless pastes:", len(cache))


def features_for(rows):
    out = []
    for r in rows:
        img = Image.open(r["path"]).convert("RGB")
        b = largest_face(img, det)
        res = seam.analyse_seam(img, b, with_map=False, model={}) if b else None
        out.append((r, b, res))
    return out


def load_rows():
    return list(csv.DictReader(open(OUT / "manifest.csv", encoding="utf-8")))


def feature_table(rows):
    res = []
    for r in rows:
        img = Image.open(r["path"]).convert("RGB")
        b = largest_face(img, det)
        if b is None:
            res.append((r, None, "no face"))
            continue
        feats, reason, _ = seam.extract(np.asarray(img), b)
        res.append((r, feats, reason))
    return res


def fit() -> dict:
    rows = load_rows()
    tr = [x for x in feature_table([r for r in rows if r["split"] == "train" and (r["tier"] in FIT_TIERS or r["tier"] in ("real", "real_jpeg"))]) if x[1]]
    X = np.array([[f[n] for n in seam.FEATURES] for _, f, _ in tr])
    y = np.array([int(r["label"]) for r, _, _ in tr])
    mean, std = X.mean(0), X.std(0) + 1e-6
    clf = LogisticRegression(C=0.5, class_weight="balanced", max_iter=1000).fit((X - mean) / std, y)
    model = {"version": "seam-lr-v1", "mean": dict(zip(seam.FEATURES, map(float, mean))), "std": dict(zip(seam.FEATURES, map(float, std))),
             "coef": dict(zip(seam.FEATURES, map(float, clf.coef_[0]))), "intercept": float(clf.intercept_[0]), "threshold": 0.5}
    va = [x for x in feature_table([r for r in rows if r["split"] == "val" and r["tier"] in ("real", "real_jpeg")]) if x[1]]
    scores = np.array([seam.paste_probability(f, model) for _, f, _ in va])
    model["threshold"] = float(max(np.percentile(scores, 95), 0.5))  # at most about 5% of validation real frames flagged
    model["fitted_on"] = {"train_rows": int(len(tr)), "validation_real_rows": int(len(va)), "tiers": FIT_TIERS}
    seam.MODEL_PATH.write_text(json.dumps(model, indent=1), encoding="utf-8")
    seam._model_cache.clear()
    print("coefficients:", {k: round(v, 2) for k, v in model["coef"].items()}, "threshold", round(model["threshold"], 3))
    return model


def zone_share(heat, crop_box, box, shape):
    """(share of the map's energy inside the neck/jaw zone, whether the map's peak is in the zone), in original image coordinates."""
    left, top, side = crop_box
    canvas = np.zeros(shape[:2], np.float32)
    s = int(round(side))
    resized = cv2.resize(heat.astype(np.float32), (s, s))
    l, t = int(round(left)), int(round(top))
    canvas[t:t + s, l:l + s] = resized[: canvas.shape[0] - t, : canvas.shape[1] - l]
    zone = np.zeros(shape[:2], bool)
    zone[int(box.y + 0.75 * box.h):int(box.y + 1.75 * box.h), int(box.x - 0.1 * box.w):int(box.x + 1.1 * box.w)] = True
    total = canvas.sum()
    if total < 1e-3:
        return None, None
    return float(canvas[zone].sum() / total), bool(zone[np.unravel_index(canvas.argmax(), canvas.shape)])


def evaluate() -> dict:
    model = seam.load_model()
    rows = [r for r in load_rows() if r["split"] == "test"]
    table = feature_table(rows)
    report = {"model": model["version"], "threshold": model["threshold"], "tiers": {}}
    real = [(r, f) for r, f, _ in table if r["tier"] == "real" and f]
    real_scores = np.array([seam.paste_probability(f, model) for _, f in real])
    for tier in TIERS + TEST_ONLY + ["real", "real_jpeg", "ai_swap"]:
        sel = [(r, f, why) for r, f, why in table if r["tier"] == tier]
        ok = [(r, f) for r, f, _ in sel if f]
        sc = np.array([seam.paste_probability(f, model) for _, f in ok])
        entry = {"images": len(sel), "assessable": len(ok), "flagged_of_assessable": float((sc >= model["threshold"]).mean()) if len(sc) else None}
        if (tier in TIERS or tier in TEST_ONLY) and len(sc):
            entry["auc_vs_real"] = float(roc_auc_score([0] * len(real_scores) + [1] * len(sc), list(real_scores) + list(sc)))
        report["tiers"][tier] = entry
    # where the heat map points: seam map vs the deep model's Grad-CAM, on pasted test images
    from app.explainability.render import overlay  # noqa: F401
    from app.media.faces import CROP_MARGIN, crop_face
    from app.models.hybrid_model import HybridModel
    from app.config import Settings
    from training.paste_eval import zone_share as zs  # noqa: PLC0415
    import os
    net = HybridModel(Path(os.environ.get("AI_MODEL_DIR", str(Path(__file__).resolve().parents[1] / "models_v2"))))
    from app.media.preprocess import preprocess_image
    loc = {"seam_map": {"share": [], "peak": []}, "gradcam": {"share": [], "peak": []}}
    n = 0
    for r, f, _ in table:
        if r["tier"] not in FIT_TIERS or not f or seam.paste_probability(f, model) < model["threshold"]:
            continue  # only images where the seam analysis itself flags a paste
        img = Image.open(r["path"]).convert("RGB")
        b = largest_face(img, det)
        res = seam.analyse_seam(img, b)
        s, p = zs(res.heat, res.crop_box, b, np.asarray(img).shape)
        if s is not None:
            loc["seam_map"]["share"].append(s); loc["seam_map"]["peak"].append(p)
        crop = crop_face(img, det)
        cams, _ = net.explain(np.stack([preprocess_image(crop, center_crop=False)]))
        side = min(max(b.w, b.h) * CROP_MARGIN, float(min(img.size)))
        cx, cy = b.x + b.w / 2, b.y + b.h / 2
        cb = (min(max(cx - side / 2, 0), img.size[0] - side), min(max(cy - side / 2, 0), img.size[1] - side), side)
        s2, p2 = zs(cams[0], cb, b, np.asarray(img).shape)
        if s2 is not None:
            loc["gradcam"]["share"].append(s2); loc["gradcam"]["peak"].append(p2)
        n += 1
        if n >= 150:
            break
    report["heat_map_location"] = {k: {"images": len(v["share"]), "mean_share_in_neck_jaw_zone": float(np.mean(v["share"])), "peak_in_neck_jaw_zone": float(np.mean(v["peak"]))} for k, v in loc.items()}
    (OUT / "report.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(json.dumps(report, indent=1))
    return report


def endtoend() -> dict:
    """Final verdict of the whole pipeline (deep model + seam analysis) per tier, using the real service code path."""
    import dataclasses
    from app.config import Settings
    from app.inference.pipeline import analyse
    from app.models.hybrid_model import HybridModel

    model = HybridModel(Path(__file__).resolve().parents[1] / "models_v2")
    base = dataclasses.replace(Settings.from_env(), inference_mode="model", max_explained_items=0)
    rows = [r for r in load_rows() if r["split"] == "test"]
    out = {}
    for tier in ["real", "real_jpeg", "hard", "feathered", "colour_matched", "poisson", "varied", "seamless", "ai_swap"]:
        counts = {"images": 0, "MANIPULATED_LIKE": 0, "INCONCLUSIVE": 0, "REAL_LIKE": 0, "deep_only_not_real_like": 0, "raised_by_paste_check": 0}
        for r in [x for x in rows if x["tier"] == tier]:
            res = analyse(Path(r["path"]), "IMAGE", model, base)
            if res.aggregate.truthScore is None:
                continue
            counts["images"] += 1
            counts[res.aggregate.predictedClass] += 1
            counts["raised_by_paste_check"] += int(bool(res.aggregate.paste and res.aggregate.paste.raisedVerdict))
        out[tier] = counts
        n = max(counts["images"], 1)
        print(f"{tier:15s} n={counts['images']:3d}  manipulated-like {counts['MANIPULATED_LIKE'] / n:.2f}  inconclusive {counts['INCONCLUSIVE'] / n:.2f}  real-like {counts['REAL_LIKE'] / n:.2f}  raised by paste check {counts['raised_by_paste_check'] / n:.2f}")
    (OUT / "endtoend.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    return out


if __name__ == "__main__":
    step = sys.argv[1] if len(sys.argv) > 1 else "all"
    if step in ("build", "all"):
        build()
    if step in ("varied", "all"):
        add_varied()
    if step == "seamless":
        add_seamless()
    if step in ("fit", "all"):
        fit()
    if step in ("eval", "all"):
        evaluate()
    if step in ("endtoend",):
        endtoend()
