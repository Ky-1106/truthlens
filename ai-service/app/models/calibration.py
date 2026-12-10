"""Probability calibration and decision thresholds, fitted on VALIDATION data only (PRD 7.2/7.3).

* Temperature scaling: p = sigmoid(logit / T), T fitted by minimising NLL on validation logits.
* Thresholds: p <= t_low -> Real-like, p >= t_high -> Manipulated-like, otherwise Inconclusive.
  Risk bands use the same thresholds (LOW / MEDIUM / HIGH). They are versioned in calibration.json.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Optional

import numpy as np
import torch

# Floor: on a small, perfectly separable validation set the NLL optimum drifts towards T -> 0, which
# would make the model wildly overconfident. 0.25 still allows genuine sharpening.
MIN_TEMPERATURE = 0.25
MAX_TEMPERATURE = 20.0


def sigmoid(x: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-np.clip(x, -50, 50)))


def fit_temperature(logits: np.ndarray, labels: np.ndarray) -> float:
    """Return T > 0 minimising binary NLL of sigmoid(logits / T) on the validation set."""
    z = torch.tensor(logits, dtype=torch.float64)
    y = torch.tensor(labels, dtype=torch.float64)
    log_t = torch.zeros(1, dtype=torch.float64, requires_grad=True)
    opt = torch.optim.LBFGS([log_t], lr=0.1, max_iter=200)
    bce = torch.nn.BCEWithLogitsLoss()

    def closure():
        opt.zero_grad()
        loss = bce(z / torch.exp(log_t), y)
        loss.backward()
        return loss

    opt.step(closure)
    return float(np.clip(torch.exp(log_t).item(), MIN_TEMPERATURE, MAX_TEMPERATURE))


def expected_calibration_error(probs: np.ndarray, labels: np.ndarray, bins: int = 10) -> float:
    """ECE of the manipulated-class probability (equal-width bins)."""
    edges = np.linspace(0.0, 1.0, bins + 1)
    ece, n = 0.0, len(probs)
    for lo, hi in zip(edges[:-1], edges[1:]):
        mask = (probs >= lo) & ((probs < hi) if hi < 1.0 else (probs <= hi))
        if mask.any():
            ece += mask.sum() / n * abs(probs[mask].mean() - labels[mask].mean())
    return float(ece)


def choose_thresholds(probs: np.ndarray, labels: np.ndarray, target_precision: float = 0.9) -> tuple[float, float]:
    """Pick (t_low, t_high) on validation data.

    t_high: smallest threshold whose 'manipulated' precision >= target (else the Youden-optimal point).
    t_low : largest threshold whose 'real' precision (NPV) >= target (else the Youden-optimal point).
    Guarantees t_low < t_high so an Inconclusive band can exist.
    """
    candidates = np.unique(np.round(probs, 4))
    best_youden, youden_t = -1.0, 0.5
    t_high: Optional[float] = None
    t_low: Optional[float] = None
    pos, neg = labels == 1, labels == 0
    for t in candidates:
        pred_pos = probs >= t
        tp, fp = (pred_pos & pos).sum(), (pred_pos & neg).sum()
        tpr = tp / max(pos.sum(), 1)
        fpr = fp / max(neg.sum(), 1)
        if tpr - fpr > best_youden:
            best_youden, youden_t = tpr - fpr, float(t)
        if tp + fp > 0 and tp / (tp + fp) >= target_precision and t_high is None:
            t_high = float(t)
    for t in candidates[::-1]:
        pred_neg = probs <= t
        tn, fn = (pred_neg & neg).sum(), (pred_neg & pos).sum()
        if tn + fn > 0 and tn / (tn + fn) >= target_precision:
            t_low = float(t)
            break
    high = t_high if t_high is not None else youden_t
    low = t_low if t_low is not None else youden_t
    if low >= high:  # no separable region: collapse to a narrow band around the best single threshold
        low, high = max(0.0, youden_t - 0.05), min(1.0, youden_t + 0.05)
    return low, high


@dataclass(frozen=True)
class Calibration:
    temperature: float
    t_low: float
    t_high: float
    ece_before: float
    ece_after: float
    val_samples: int
    version: str = "temperature-scaling-v1"

    def probability(self, logit: float) -> float:
        return float(sigmoid(np.array(logit / self.temperature)))

    def classify(self, p_manipulated: float) -> str:
        if p_manipulated >= self.t_high:
            return "MANIPULATED_LIKE"
        if p_manipulated <= self.t_low:
            return "REAL_LIKE"
        return "INCONCLUSIVE"

    def risk_band(self, p_manipulated: float) -> str:
        if p_manipulated >= self.t_high:
            return "HIGH"
        if p_manipulated <= self.t_low:
            return "LOW"
        return "MEDIUM"

    def save(self, path: Path) -> None:
        path.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> "Calibration":
        return cls(**json.loads(path.read_text(encoding="utf-8")))


def fit_calibration(val_logits: np.ndarray, val_labels: np.ndarray) -> Calibration:
    """Fit temperature + thresholds from validation logits (labels: 1 = manipulated)."""
    if len(np.unique(val_labels)) < 2:
        raise ValueError("Validation labels must contain both classes to calibrate.")
    temp = fit_temperature(val_logits, val_labels)
    before = sigmoid(val_logits)
    after = sigmoid(val_logits / temp)
    t_low, t_high = choose_thresholds(after, val_labels)
    return Calibration(
        temperature=temp,
        t_low=t_low,
        t_high=t_high,
        ece_before=expected_calibration_error(before, val_labels),
        ece_after=expected_calibration_error(after, val_labels),
        val_samples=int(len(val_labels)),
    )
