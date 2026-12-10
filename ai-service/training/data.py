"""PyTorch dataset over extracted face crops (frames.csv: crop,label,split,video)."""

from __future__ import annotations

import csv
from pathlib import Path

import torch
from PIL import Image
from torch.utils.data import Dataset, WeightedRandomSampler
from torchvision import transforms as T

MEAN = (0.485, 0.456, 0.406)
STD = (0.229, 0.224, 0.225)
SIZE = 224


def train_transform() -> T.Compose:
    return T.Compose([
        T.RandomResizedCrop(SIZE, scale=(0.8, 1.0), ratio=(0.9, 1.1)),
        T.RandomHorizontalFlip(),
        T.ColorJitter(brightness=0.1, contrast=0.1, saturation=0.1),
        T.RandomApply([T.GaussianBlur(3, sigma=(0.1, 1.0))], p=0.1),
        T.ToTensor(),
        T.Normalize(MEAN, STD),
    ])


def eval_transform() -> T.Compose:
    # Crops are already 224x224 (same recipe as inference); no resizing artefacts are introduced.
    return T.Compose([T.Resize((SIZE, SIZE)), T.ToTensor(), T.Normalize(MEAN, STD)])


def read_rows(frames_csv: Path, split: str) -> list[dict]:
    with open(frames_csv, newline="", encoding="utf-8") as f:
        return [r for r in csv.DictReader(f) if r["split"] == split]


class FrameDataset(Dataset):
    def __init__(self, rows: list[dict], train: bool) -> None:
        self.rows = rows
        self.transform = train_transform() if train else eval_transform()

    def __len__(self) -> int:
        return len(self.rows)

    def __getitem__(self, i: int):
        r = self.rows[i]
        img = Image.open(r["crop"]).convert("RGB")
        return self.transform(img), torch.tensor(float(r["label"])), i


def balanced_sampler(rows: list[dict], num_samples: int = 0) -> WeightedRandomSampler:
    """Balance real/fake per epoch, and balance datasets when rows carry a ``domain`` column.

    Celeb-DF has ~5x more fake than real frames. With several datasets, each (domain, label) cell gets equal total weight,
    so a small new dataset (e.g. RTFS) is not drowned out by the large one. Without a ``domain`` column this is plain
    class balancing, exactly as in the first training run.

    ``num_samples`` > 0 shortens an epoch: frames of one video are near-duplicates, so a full pass over every frame is
    mostly redundant. Sampling is with replacement, so each epoch sees a fresh random subset.
    """
    cells = [(r.get("domain", ""), int(r["label"])) for r in rows]
    counts: dict[tuple[str, int], int] = {}
    for c in cells:
        counts[c] = counts.get(c, 0) + 1
    weights = [1.0 / counts[c] for c in cells]
    return WeightedRandomSampler(weights, num_samples=num_samples or len(rows), replacement=True)
