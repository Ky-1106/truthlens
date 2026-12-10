"""MOCK model: deterministic placeholder values used ONLY to test service communication.

It does not look at image content in any meaningful way and is not a detector. Every response
produced with it is labelled inferenceMode=MOCK and must never be presented as a real result.
"""

from __future__ import annotations

import hashlib

import numpy as np

from app.models.base import ModelInfo

MOCK_MODEL_VERSION = "mock-0.1 (NOT A REAL MODEL)"


class MockModel:
    info = ModelInfo(inference_mode="MOCK", model_version=MOCK_MODEL_VERSION)

    def predict(self, batch: np.ndarray) -> list[float]:
        out: list[float] = []
        for item in batch:
            digest = hashlib.sha256(np.ascontiguousarray(item).tobytes()).digest()
            out.append(int.from_bytes(digest[:4], "big") / 2**32)
        return out
