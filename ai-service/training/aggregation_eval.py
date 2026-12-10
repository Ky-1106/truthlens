"""Compare ways to combine per-frame probabilities into one video-level score (PRD 7.4).

Strategies are scored on the VALIDATION split to pick a decision threshold; that threshold is then applied, unchanged,
to the TEST split. Bootstrap (over videos) gives 95% intervals, because a handful of videos can move any metric.
Only 8 frames per video exist in the extracted crops, so this says nothing about 16-frame behaviour.

Usage:  python -m training.aggregation_eval --model-dir models \
            --frames-csv "<datasets>/celeb-df-v2/crops/frames.csv" --out models/aggregation_report.json
"""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path

import numpy as np
from sklearn.metrics import roc_auc_score

from training.data import read_rows
from training.evaluate import collect_logits

STRATEGIES = {
    "mean": lambda p: float(np.mean(p)),
    "median": lambda p: float(np.median(p)),
    "max": lambda p: float(np.max(p)),
    "top3_mean": lambda p: float(np.mean(np.sort(p)[-3:])),
    "vote_fraction_above_0.5": lambda p: float(np.mean(np.asarray(p) >= 0.5)),
}


def per_video(rows: list[dict], probs: np.ndarray) -> tuple[list[np.ndarray], np.ndarray]:
    groups: dict[str, list[int]] = defaultdict(list)
    for i, r in enumerate(rows):
        groups[r["video"]].append(i)
    vids = list(groups.values())
    return [probs[idx] for idx in vids], np.array([int(rows[idx[0]]["label"]) for idx in vids])


def youden_threshold(scores: np.ndarray, labels: np.ndarray) -> float:
    best, thr = -1.0, 0.5
    for t in np.unique(scores):
        pred = scores >= t
        j = (pred & (labels == 1)).sum() / max((labels == 1).sum(), 1) - (pred & (labels == 0)).sum() / max((labels == 0).sum(), 1)
        if j > best:
            best, thr = j, float(t)
    return thr


def accuracy(scores, labels, thr):
    return float(((scores >= thr).astype(int) == labels).mean())


def bootstrap_ci(scores: np.ndarray, labels: np.ndarray, thr: float, n: int = 1000, seed: int = 0) -> dict:
    rng = np.random.default_rng(seed)
    aucs, accs = [], []
    for _ in range(n):
        idx = rng.integers(0, len(labels), len(labels))
        if len(np.unique(labels[idx])) < 2:
            continue
        aucs.append(roc_auc_score(labels[idx], scores[idx]))
        accs.append(accuracy(scores[idx], labels[idx], thr))
    lo, hi = np.percentile(aucs, [2.5, 97.5]), np.percentile(accs, [2.5, 97.5])
    return {"auc_ci95": [float(lo[0]), float(lo[1])], "acc_ci95": [float(hi[0]), float(hi[1])]}


def main() -> None:
    from app.models.calibration import Calibration
    from app.models.hybrid_model import CALIBRATION_NAME, HybridModel

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model-dir", type=Path, required=True)
    ap.add_argument("--frames-csv", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()

    model = HybridModel(args.model_dir)
    temp = Calibration.load(args.model_dir / CALIBRATION_NAME).temperature
    data = {}
    for split in ("val", "test"):
        rows = read_rows(args.frames_csv, split)
        logits = collect_logits(model._net, rows, model.device)
        probs = 1.0 / (1.0 + np.exp(-np.clip(logits / temp, -50, 50)))
        frames, labels = per_video(rows, probs)
        data[split] = (frames, labels)

    report = {"note": "8 frames per video; threshold chosen on validation (Youden), applied unchanged to test",
              "videos": {s: int(len(d[1])) for s, d in data.items()}, "strategies": {}}
    print(f"{'strategy':26s} {'val AUC':>8s} {'thr':>6s} | {'test AUC':>8s} [95% CI]        {'test acc':>8s} [95% CI]")
    for name, fn in STRATEGIES.items():
        v_scores = np.array([fn(p) for p in data["val"][0]])
        t_scores = np.array([fn(p) for p in data["test"][0]])
        v_lab, t_lab = data["val"][1], data["test"][1]
        thr = youden_threshold(v_scores, v_lab)
        ci = bootstrap_ci(t_scores, t_lab, thr)
        row = {"val_auc": float(roc_auc_score(v_lab, v_scores)), "threshold_from_val": thr,
               "test_auc": float(roc_auc_score(t_lab, t_scores)), "test_accuracy": accuracy(t_scores, t_lab, thr), **ci}
        report["strategies"][name] = row
        print(f"{name:26s} {row['val_auc']:8.3f} {thr:6.3f} | {row['test_auc']:8.3f} [{ci['auc_ci95'][0]:.3f}, {ci['auc_ci95'][1]:.3f}]"
              f"   {row['test_accuracy']:8.3f} [{ci['acc_ci95'][0]:.3f}, {ci['acc_ci95'][1]:.3f}]")
    args.out.write_text(json.dumps(report, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
