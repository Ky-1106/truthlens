"""Model interface. The hybrid EfficientNet-B0 + ViT-B/16 model (Phase 3) implements this same
contract, so the pipeline, Java backend and extension never change when the model is swapped in."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

import numpy as np


@dataclass(frozen=True)
class ModelInfo:
    inference_mode: str  # "MOCK" or "MODEL"
    model_version: str


class DeepfakeModel(Protocol):
    info: ModelInfo

    def predict(self, batch: np.ndarray) -> list[float]:
        """Return p(manipulated) in [0, 1] (calibrated, for a real model) per item of an (N,3,H,W) batch."""
        ...
