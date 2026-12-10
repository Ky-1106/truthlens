"""Evaluate the TRAINED model on an unseen deepfake stress-test set (evaluation only, never training).

Runs every video through the same pipeline the live service uses (sample frames, Haar face crop, hybrid model,
mean of calibrated frame probabilities, calibrated decision bands). Nothing is tuned on this set: the decision bands
come from the Celeb-DF validation calibration. Reports ROC-AUC, the service's own verdicts, and per-generator results with
bootstrap 95% intervals, plus how many videos could not be scored (no usable face).

Manifest format (stress_manifest.json): {"items": [{"real": "<dir>/<file>", "fake": "<dir>/<file>", "generator": "..."}]},
files under <videos-root>/<dir>/<file>.

Usage:  python -m training.stress_eval --model-dir models --manifest <datasets>/stress-rtfs/stress_manifest.json \
            --videos-root <datasets>/stress-rtfs/videos --name rtfs-10k-stress --out models/stress_report_rtfs.json
"""

from __future__ import annotations

import argparse
import dataclasses
import json
from pathlib import Path

import numpy as np
from sklearn.metrics import roc_auc_score

from app.config import Settings
from app.inference.pipeline import analyse


def wilson(k: int, n: int, z: float = 1.96) -> list[float]:
    if n == 0:
        return [float("nan"), float("nan")]
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    r = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return [float((c - r) / d), float((c + r) / d)]


def rate(k: int, n: int) -> dict:
    return {"k": int(k), "n": int(n), "rate": (k / n if n else None), "ci95": wilson(k, n)}


def bootstrap_auc(labels: np.ndarray, scores: np.ndarray, n: int = 2000, seed: int = 0) -> list[float]:
    rng = np.random.default_rng(seed)
    aucs = []
    for _ in range(n):
        idx = rng.integers(0, len(labels), len(labels))
        if len(np.unique(labels[idx])) == 2:
            aucs.append(roc_auc_score(labels[idx], scores[idx]))
    return [float(x) for x in np.percentile(aucs, [2.5, 97.5])]


def score_video(path: Path, model, settings) -> dict:
    r = analyse(path, "VIDEO", model, settings)
    truth = r.aggregate.truthScore
    return {"p": None if truth is None else 1.0 - truth / 100.0, "verdict": r.aggregate.predictedClass,
            "frames_scored": r.coverage.scored, "frames_analysed": r.coverage.analysed}


def main() -> None:
    from app.models.hybrid_model import HybridModel

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model-dir", type=Path, required=True)
    ap.add_argument("--manifest", type=Path, required=True)
    ap.add_argument("--videos-root", type=Path, required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--extra", type=Path, nargs="*", default=[], help="extra single videos (case studies), reported separately")
    ap.add_argument("--frames", type=int, default=16)
    args = ap.parse_args()

    model = HybridModel(args.model_dir)
    settings = dataclasses.replace(Settings.from_env(), inference_mode="model", max_explained_items=0,
                                   video_sample_frames=args.frames)
    items = json.loads(args.manifest.read_text(encoding="utf-8"))["items"]

    rows = []
    for n, it in enumerate(items, 1):
        for label, key in ((0, "real"), (1, "fake")):
            rel = it[key]
            res = score_video(args.videos_root / rel.split("/")[0] / rel.split("/")[1], model, settings)
            rows.append({"label": label, "generator": it["generator"] if label else "real", "file": rel, **res})
        if n % 16 == 0:
            print(f"{n}/{len(items)} pairs scored", flush=True)

    scored = [r for r in rows if r["p"] is not None]
    y = np.array([r["label"] for r in scored])
    p = np.array([r["p"] for r in scored])
    report = {
        "dataset": args.name, "frames_per_video": args.frames, "claim_allowed": True,
        "note": "Evaluation only; nothing tuned on this set. Decision bands from the Celeb-DF validation calibration.",
        "videos": {"real": sum(1 for r in rows if r["label"] == 0), "fake": sum(1 for r in rows if r["label"] == 1)},
        "unscorable_no_face": {"real": sum(1 for r in rows if r["label"] == 0 and r["p"] is None),
                               "fake": sum(1 for r in rows if r["label"] == 1 and r["p"] is None)},
        "roc_auc": float(roc_auc_score(y, p)) if len(np.unique(y)) == 2 else None,
        "roc_auc_ci95": bootstrap_auc(y, p) if len(np.unique(y)) == 2 else None,
        "mean_p": {"real": float(p[y == 0].mean()), "fake": float(p[y == 1].mean())},
    }
    verdicts = {}
    for name, sel in (("real", [r for r in rows if r["label"] == 0]), *[(g, [r for r in rows if r["generator"] == g and r["label"] == 1])
                                                                       for g in sorted({r["generator"] for r in rows if r["label"] == 1})],
                      ("all_fake", [r for r in rows if r["label"] == 1])):
        v = [r["verdict"] if r["p"] is not None else "UNSCORED" for r in sel]
        verdicts[name] = {"n": len(v), **{c: v.count(c) for c in ("MANIPULATED_LIKE", "INCONCLUSIVE", "REAL_LIKE", "UNSCORED")}}
    report["verdict_counts"] = verdicts
    nf, nr = verdicts["all_fake"], verdicts["real"]
    report["fake_flagged_manipulated"] = rate(nf["MANIPULATED_LIKE"], nf["n"])
    report["fake_called_clean"] = rate(nf["REAL_LIKE"], nf["n"])
    report["real_flagged_manipulated"] = rate(nr["MANIPULATED_LIKE"], nr["n"])
    report["per_generator_flagged"] = {g: rate(v["MANIPULATED_LIKE"], v["n"]) for g, v in verdicts.items() if g not in ("real", "all_fake")}

    extras = []
    for path in args.extra:
        e = score_video(path, model, settings)
        extras.append({"file": path.name, **e})
    report["case_studies"] = extras

    args.out.write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
