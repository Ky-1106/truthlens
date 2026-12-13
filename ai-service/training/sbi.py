"""Self-blended images (after Shiohara & Yamasaki, CVPR 2022) plus stronger real-world degradation, for better generalisation.

A "self-blended" fake is made from ONE real face crop: two slightly different versions of it (colour, sharpness, resolution, small shift and
scale) are blended through a soft, irregular face mask. The result carries the blending boundary and statistics mismatch that face-swap tools
leave, without depending on any particular generator.

Difference from the paper: the original builds the mask from facial landmarks; the project only has Haar face crops (face centred, margin 1.3),
so the mask here is a randomly distorted ellipse over the central face region. This is a landmark-free approximation and must be described so.
"""

from __future__ import annotations

import io
import random

import cv2
import numpy as np
import torch
from PIL import Image
from torch.utils.data import Dataset, WeightedRandomSampler
from torchvision import transforms as T

from training.data import MEAN, SIZE, STD


def face_mask(size: int = SIZE) -> np.ndarray:
    """Soft irregular mask in [0, 1] covering a random part of the central face."""
    cx = size * (0.5 + random.uniform(-0.04, 0.04))
    cy = size * (0.52 + random.uniform(-0.05, 0.05))
    ax = size * random.uniform(0.22, 0.36)
    ay = size * random.uniform(0.28, 0.42)
    angles = np.linspace(0, 2 * np.pi, 24, endpoint=False)
    jitter = np.array([random.uniform(0.85, 1.12) for _ in angles])
    pts = np.stack([cx + ax * jitter * np.cos(angles), cy + ay * jitter * np.sin(angles)], axis=1).astype(np.int32)
    m = np.zeros((size, size), np.float32)
    cv2.fillPoly(m, [pts], 1.0)
    if random.random() < 0.3:  # lower face only (mouth / jaw swaps)
        m[: int(size * random.uniform(0.40, 0.55))] = 0
    k = random.choice([7, 11, 17, 25, 31])
    m = cv2.GaussianBlur(m, (k, k), 0)
    return m * random.choice([0.5, 0.75, 1.0, 1.0, 1.0])


def _appearance(img: np.ndarray) -> np.ndarray:
    """Small colour, brightness, sharpness or resolution change."""
    out = img.astype(np.float32)
    out = out * np.array([random.uniform(0.92, 1.08) for _ in range(3)], np.float32)
    out = (out - 128) * random.uniform(0.9, 1.1) + 128 + random.uniform(-10, 10)
    out = np.clip(out, 0, 255).astype(np.uint8)
    r = random.random()
    if r < 0.33:
        s = random.uniform(0.5, 0.85)
        small = cv2.resize(out, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
        out = cv2.resize(small, (img.shape[1], img.shape[0]), interpolation=cv2.INTER_LINEAR)
    elif r < 0.66:
        blur = cv2.GaussianBlur(out, (0, 0), 1.5)
        a = random.uniform(0.3, 1.0)
        out = np.clip(out * (1 + a) - blur * a, 0, 255).astype(np.uint8)
    return out


def self_blend(img: np.ndarray) -> np.ndarray:
    """img: HxWx3 uint8 RGB real face. Returns a blended 'fake' of the same shape."""
    h, w = img.shape[:2]
    source, target = img.copy(), img.copy()
    if random.random() < 0.5:
        source = _appearance(source)
    else:
        target = _appearance(target)
    scale = random.uniform(0.95, 1.05)
    dx, dy = random.uniform(-0.025, 0.025) * w, random.uniform(-0.025, 0.025) * h
    mat = np.float32([[scale, 0, (1 - scale) * w / 2 + dx], [0, scale, (1 - scale) * h / 2 + dy]])
    source = cv2.warpAffine(source, mat, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
    m = face_mask(h)[..., None]
    return np.clip(source * m + target * (1 - m), 0, 255).astype(np.uint8)


def degrade(img: np.ndarray) -> np.ndarray:
    """Random re-compression, down-scaling, blur and noise, applied to BOTH classes so they cannot become a shortcut."""
    out = img
    if random.random() < 0.3:
        s = random.uniform(0.4, 0.9)
        small = cv2.resize(out, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
        out = cv2.resize(small, (img.shape[1], img.shape[0]), interpolation=random.choice([cv2.INTER_LINEAR, cv2.INTER_CUBIC]))
    if random.random() < 0.15:
        out = cv2.GaussianBlur(out, (0, 0), random.uniform(0.3, 1.2))
    if random.random() < 0.15:
        out = np.clip(out + np.random.normal(0, random.uniform(2, 7), out.shape), 0, 255).astype(np.uint8)
    if random.random() < 0.5:
        buf = io.BytesIO()
        Image.fromarray(out).save(buf, "JPEG", quality=random.randint(35, 95))
        out = np.asarray(Image.open(buf).convert("RGB"))
    return out


class SBIDataset(Dataset):
    """Training rows plus one virtual self-blended row for every real row (label 1, domain 'sbi')."""

    def __init__(self, rows: list[dict]) -> None:
        self.rows = list(rows) + [{**r, "label": "1", "domain": "sbi", "sbi": True} for r in rows if int(r["label"]) == 0]
        self.transform = T.Compose([
            T.RandomResizedCrop(SIZE, scale=(0.8, 1.0), ratio=(0.9, 1.1)),
            T.RandomHorizontalFlip(),
            T.ColorJitter(brightness=0.1, contrast=0.1, saturation=0.1),
            T.ToTensor(),
            T.Normalize(MEAN, STD),
        ])

    def __len__(self) -> int:
        return len(self.rows)

    def __getitem__(self, i: int):
        r = self.rows[i]
        img = np.asarray(Image.open(r["crop"]).convert("RGB").resize((SIZE, SIZE)))
        if r.get("sbi"):
            img = self_blend(img)
        img = degrade(img)
        return self.transform(Image.fromarray(np.ascontiguousarray(img))), torch.tensor(float(r["label"])), i


def sbi_sampler(rows: list[dict], num_samples: int = 0, sbi_share: float = 0.2) -> WeightedRandomSampler:
    """Half real, half fake per epoch; of the fakes, ``sbi_share`` of all samples are self-blended and the rest come from the datasets.
    Within each half, datasets get equal weight (as in training.data.balanced_sampler)."""
    cells = [(r.get("domain", ""), int(r["label"]), bool(r.get("sbi"))) for r in rows]
    counts: dict = {}
    for c in cells:
        counts[c] = counts.get(c, 0) + 1
    n_real = len({c for c in counts if c[1] == 0})
    n_fake = len({c for c in counts if c[1] == 1 and not c[2]})
    share = {c: (0.5 / n_real if c[1] == 0 else sbi_share if c[2] else (0.5 - sbi_share) / n_fake) for c in counts}
    weights = [share[c] / counts[c] for c in cells]
    return WeightedRandomSampler(weights, num_samples=num_samples or len(rows), replacement=True)
