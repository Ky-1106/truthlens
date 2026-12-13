"""PasteNet: learned pasted-face detector with a seam heat map (trained by ``training/paste_net.py``).

Input is the head-and-neck crop; outputs are a paste probability and a 28x28 map of where the blend seam is. It is an additional check next to the
deepfake model and the rule-based face/neck seam analysis, and it is trained on synthetic pastes only (see docs/PASTED_FACE.md for the limits).
"""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Optional

import cv2
import numpy as np
import timm
import torch
import torch.nn as nn
import torch.nn.functional as F

SIZE = 224
MEAN, STD = np.array([0.485, 0.456, 0.406], np.float32), np.array([0.229, 0.224, 0.225], np.float32)
MODEL_DIR = Path(__file__).resolve().parents[2] / "models_paste"


class PasteNet(nn.Module):
    def __init__(self, pretrained: bool = True) -> None:
        super().__init__()
        self.backbone = timm.create_model("efficientnet_b0", pretrained=pretrained, features_only=True, out_indices=(2, 3, 4))
        ch = self.backbone.feature_info.channels()  # 40, 112, 320 at strides 8, 16, 32
        self.lat = nn.ModuleList([nn.Conv2d(c, 64, 1) for c in ch])
        self.seg = nn.Sequential(nn.Conv2d(64, 64, 3, padding=1), nn.BatchNorm2d(64), nn.ReLU(), nn.Conv2d(64, 1, 1))
        self.cls = nn.Linear(1, 1)  # the paste score is read from the seam map itself, so the highlighted area IS the evidence

    def forward(self, x):
        f1, f2, f3 = self.backbone(x)
        p = self.lat[2](f3)
        p = F.interpolate(p, size=f2.shape[-2:], mode="bilinear", align_corners=False) + self.lat[1](f2)
        p = F.interpolate(p, size=f1.shape[-2:], mode="bilinear", align_corners=False) + self.lat[0](f1)
        seg = self.seg(p)  # (B,1,28,28)
        top = seg.flatten(1).topk(8, dim=1).values.mean(1, keepdim=True)  # strongest seam responses
        return self.cls(top).squeeze(1), seg


def to_tensor(rgb_u8: np.ndarray) -> torch.Tensor:
    return torch.from_numpy(((rgb_u8.astype(np.float32) / 255.0 - MEAN) / STD).transpose(2, 0, 1))


def crop_box(box, shape, jitter: Optional[random.Random] = None):
    """Head-and-neck crop box (left, top, side), the same geometry as app.forensics.seam.head_neck_crop, with optional jitter for training."""
    x, y, w, h = box
    if jitter:
        x, y = x + jitter.uniform(-0.05, 0.05) * w, y + jitter.uniform(-0.05, 0.05) * h
        w, h = w * jitter.uniform(0.93, 1.07), h * jitter.uniform(0.93, 1.07)
    H, W = shape[:2]
    side = min(2.1 * max(w, h), float(min(W, H)))
    cx, cy = x + w / 2, y + h * 0.8
    return min(max(cx - side / 2, 0.0), W - side), min(max(cy - side / 2, 0.0), H - side), side


def crop_to(img, left, top, side, interp=cv2.INTER_AREA):
    l, t, s = int(round(left)), int(round(top)), int(round(side))
    return cv2.resize(img[t:t + s, l:l + s], (SIZE, SIZE), interpolation=interp)




class PasteDetector:
    """Loaded PasteNet with its decision threshold (fitted on validation data by training/paste_net.py)."""

    def __init__(self, directory: Path, device: torch.device) -> None:
        meta = json.loads((directory / "paste_net.json").read_text(encoding="utf-8"))
        self.threshold: float = float(meta["threshold"])
        self.strong_threshold: float = float(meta.get("manipulated_threshold", 1.1))  # 1.1 = never
        self.version: str = meta.get("version", "paste-net-v2")
        self.device = device
        self.net = PasteNet(pretrained=False)
        self.net.load_state_dict(torch.load(directory / "paste_net.pt", map_location="cpu", weights_only=True))
        self.net.to(device).eval()

    @torch.inference_mode()
    def predict(self, crops_rgb: list[np.ndarray]) -> tuple[np.ndarray, np.ndarray]:
        """crops_rgb: 224x224x3 uint8 head-and-neck crops. Returns (paste probabilities, maps 224x224 in 0-1)."""
        x = torch.stack([to_tensor(c) for c in crops_rgb]).to(self.device)
        logit, seg = self.net(x)
        maps = F.interpolate(torch.sigmoid(seg), size=(SIZE, SIZE), mode="bilinear", align_corners=False)[:, 0]
        return torch.sigmoid(logit).cpu().numpy(), maps.cpu().numpy()


_cache: dict = {}


def load_detector(device: torch.device, directory: Path = MODEL_DIR) -> Optional[PasteDetector]:
    """The trained detector, or None when its files are not present (the app then uses the rule-based check only)."""
    key = (str(directory), str(device))
    if key not in _cache:
        _cache[key] = PasteDetector(directory, device) if (directory / "paste_net.pt").is_file() and (directory / "paste_net.json").is_file() else None
    return _cache[key]
