"""Inference wrapper for a TRAINED hybrid checkpoint. Implements the DeepfakeModel interface."""

from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path

import numpy as np
import torch

from app.models.base import ModelInfo
from app.models.calibration import Calibration
from app.models.hybrid import HybridDeepfakeNet
from app.models.precision import use_fp16

log = logging.getLogger("truthlens.model")

CHECKPOINT_NAME = "hybrid_best.pt"
CALIBRATION_NAME = "calibration.json"
_BATCH = 8


class ModelFilesMissing(Exception):
    """The checkpoint or calibration file is not present: no real model is available."""


def _file_id(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:10]


class HybridModel:
    """Loads weights + calibration from a directory and returns CALIBRATED p(manipulated)."""

    def __init__(self, model_dir: Path, device: str | None = None) -> None:
        ckpt_path = model_dir / CHECKPOINT_NAME
        calib_path = model_dir / CALIBRATION_NAME
        if not ckpt_path.is_file() or not calib_path.is_file():
            raise ModelFilesMissing(f"{CHECKPOINT_NAME} and {CALIBRATION_NAME} are required in the model directory")

        self.device = torch.device(device or ("cuda" if torch.cuda.is_available() else "cpu"))
        # weights_only=True: the checkpoint may contain tensors and plain Python values only.
        checkpoint = torch.load(ckpt_path, map_location="cpu", weights_only=True)
        self.metadata: dict = checkpoint.get("metadata", {})
        self.calibration = Calibration.load(calib_path)

        net = HybridDeepfakeNet(pretrained=False)
        net.load_state_dict(checkpoint["state_dict"])
        self._net = net.to(self.device).eval()
        self._fp16 = use_fp16(self.device)

        self.info = ModelInfo(
            inference_mode="MODEL",
            model_version=f"hybrid-effb0-vitb16-{_file_id(ckpt_path)}",
        )
        self.training_preprocessing = self.metadata.get("preprocessing_version", "unknown")
        log.info("Loaded hybrid model %s on %s (calibration %s, T=%.3f)", self.info.model_version,
                 self.device, self.calibration.version, self.calibration.temperature)

    @torch.inference_mode()
    def logits(self, batch: np.ndarray) -> np.ndarray:
        out: list[np.ndarray] = []
        for start in range(0, len(batch), _BATCH):
            x = torch.from_numpy(batch[start:start + _BATCH]).to(self.device)
            with torch.autocast(device_type=self.device.type, enabled=self._fp16):
                z = self._net(x)
            out.append(z.float().cpu().numpy())
        return np.concatenate(out)

    def explain(self, batch: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Grad-CAM (EfficientNet branch) and attention rollout (ViT branch) maps for a batch.

        Returns two float arrays of shape (N, 224, 224) in [0, 1]. Always FP32, in small chunks (4 GB GPUs).
        """
        from app.explainability.attention import attention_rollout
        from app.explainability.gradcam import gradcam

        cams, atts = [], []
        for start in range(0, len(batch), 2):
            x = torch.from_numpy(batch[start:start + 2]).to(self.device)
            cams.append(gradcam(self._net, x).cpu().numpy())
            atts.append(attention_rollout(self._net, x).cpu().numpy())
        return np.concatenate(cams), np.concatenate(atts)

    def predict(self, batch: np.ndarray) -> list[float]:
        """Calibrated probability of the Manipulated-like class for each item."""
        z = self.logits(batch) / self.calibration.temperature
        return [float(p) for p in 1.0 / (1.0 + np.exp(-np.clip(z, -50, 50)))]

    def describe(self) -> str:
        return json.dumps({"version": self.info.model_version, "device": str(self.device)})
