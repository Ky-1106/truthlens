"""Evaluation: frame-level and video-level metrics, confusion matrix, latency (PRD section 7.2).

Only numbers produced by running this on a real dataset may be quoted. Reports written for
synthetic smoke-test data are stamped ``"claim_allowed": false``.

Usage (after training):
    python -m training.evaluate --model-dir models --frames-csv crops/celebdf_v2/frames.csv \
        --split test --name celebdf-v2-test --out reports/celebdf_v2_test.json
"""

from __future__ import annotations

import argparse
import json
import platform
import time
from collections import defaultdict
from pathlib import Path

import numpy as np
import torch
from sklearn.metrics import (accuracy_score, confusion_matrix, f1_score, precision_score, recall_score,
                             roc_auc_score)
from torch.utils.data import DataLoader

from training.data import FrameDataset, read_rows


def binary_metrics(labels: np.ndarray, probs: np.ndarray, threshold: float = 0.5) -> dict:
    pred = (probs >= threshold).astype(int)
    out = {
        "n": int(len(labels)),
        "threshold": threshold,
        "accuracy": float(accuracy_score(labels, pred)),
        "precision": float(precision_score(labels, pred, zero_division=0)),
        "recall": float(recall_score(labels, pred, zero_division=0)),
        "f1": float(f1_score(labels, pred, zero_division=0)),
        "confusion_matrix": confusion_matrix(labels, pred, labels=[0, 1]).tolist(),  # [[TN,FP],[FN,TP]]
    }
    out["roc_auc"] = float(roc_auc_score(labels, probs)) if len(np.unique(labels)) == 2 else None
    return out


def video_level(videos: list[str], labels: np.ndarray, probs: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Mean probability per source video (the aggregation strategy used by the service)."""
    groups: dict[str, list[int]] = defaultdict(list)
    for i, v in enumerate(videos):
        groups[v].append(i)
    vid_labels = np.array([labels[idx[0]] for idx in groups.values()])
    vid_probs = np.array([probs[idx].mean() for idx in groups.values()])
    return vid_labels, vid_probs


def decision_summary(probs: np.ndarray, labels: np.ndarray, t_low: float, t_high: float) -> dict:
    """How the Real-like / Manipulated-like / Inconclusive bands behave on this data."""
    decided = (probs <= t_low) | (probs >= t_high)
    pred = (probs >= t_high).astype(int)
    return {
        "t_low": t_low, "t_high": t_high,
        "inconclusive_rate": float(1.0 - decided.mean()),
        "accuracy_on_decided": float((pred[decided] == labels[decided]).mean()) if decided.any() else None,
    }


@torch.inference_mode()
def collect_logits(net, rows: list[dict], device: torch.device, batch_size: int = 32, workers: int = 2,
                   amp: bool = False):
    loader = DataLoader(FrameDataset(rows, train=False), batch_size=batch_size, shuffle=False, num_workers=workers)
    logits = []
    for x, _, _ in loader:
        with torch.autocast(device_type=device.type, enabled=amp):
            logits.append(net(x.to(device)).float().cpu().numpy())
    return np.concatenate(logits)


@torch.inference_mode()
def measure_latency(net, device: torch.device, runs: int = 50) -> dict:
    """Forward-pass latency for one 224x224 face crop (model only, excludes decode and face detection)."""
    x = torch.randn(1, 3, 224, 224, device=device)
    for _ in range(10):  # warm-up
        net(x)
    times = []
    for _ in range(runs):
        if device.type == "cuda":
            torch.cuda.synchronize()
        t0 = time.perf_counter()
        net(x)
        if device.type == "cuda":
            torch.cuda.synchronize()
        times.append((time.perf_counter() - t0) * 1000)
    return {
        "batch_size": 1, "runs": runs,
        "median_ms": float(np.median(times)), "p95_ms": float(np.percentile(times, 95)),
        "device": torch.cuda.get_device_name(0) if device.type == "cuda" else platform.processor() or "cpu",
        "torch": torch.__version__,
    }


def evaluate_rows(net, rows: list[dict], device, temperature: float, t_low: float, t_high: float,
                  name: str, synthetic: bool = False, trial: bool = False, amp: bool = False) -> dict:
    logits = collect_logits(net, rows, device, amp=amp)
    labels = np.array([int(r["label"]) for r in rows])
    probs = 1.0 / (1.0 + np.exp(-np.clip(logits / temperature, -50, 50)))
    vid_labels, vid_probs = video_level([r["video"] for r in rows], labels, probs)
    return {
        "dataset": name,
        "claim_allowed": not (synthetic or trial),
        "warning": ("SYNTHETIC SMOKE-TEST DATA: these numbers say nothing about real performance." if synthetic
                    else "TRIAL RUN with truncated training: for timing only, NOT a result." if trial else None),
        "frame_level": binary_metrics(labels, probs),
        "video_level": binary_metrics(vid_labels, vid_probs),
        "video_level_decision_bands": decision_summary(vid_probs, vid_labels, t_low, t_high),
        "latency": measure_latency(net, device),
        "calibrated": True,
    }


def main() -> None:
    from app.models.calibration import Calibration
    from app.models.hybrid_model import CALIBRATION_NAME, CHECKPOINT_NAME, HybridModel

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model-dir", type=Path, required=True)
    ap.add_argument("--frames-csv", type=Path, required=True)
    ap.add_argument("--split", default="test")
    ap.add_argument("--name", required=True, help="dataset name recorded in the report")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--synthetic", action="store_true")
    args = ap.parse_args()

    model = HybridModel(args.model_dir)
    calib = Calibration.load(args.model_dir / CALIBRATION_NAME)
    rows = read_rows(args.frames_csv, args.split)
    report = evaluate_rows(model._net, rows, model.device, calib.temperature, calib.t_low, calib.t_high,
                           args.name, args.synthetic)
    report["model_version"] = model.info.model_version
    report["checkpoint"] = CHECKPOINT_NAME
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
