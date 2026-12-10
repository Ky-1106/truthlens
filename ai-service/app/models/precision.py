"""Choose FP16 or FP32 for the GPU.

GTX 16-series cards (e.g. GTX 1650) have no tensor cores, and FP16 autocast measured ~3x SLOWER than
FP32 on a GTX 1650 with this model (11 vs 32 images/s). Auto mode therefore uses FP32 there and FP16
on other CUDA GPUs. Override with AI_PRECISION=fp16|fp32 (inference) or --precision (training).
"""

from __future__ import annotations

import os

import torch


def use_fp16(device: torch.device, override: str = "auto") -> bool:
    mode = (override or "auto").lower()
    if mode == "auto":
        mode = os.environ.get("AI_PRECISION", "auto").lower()
    if mode == "fp16":
        return device.type == "cuda"
    if mode == "fp32" or device.type != "cuda":
        return False
    name = torch.cuda.get_device_name(device)
    return "GTX 16" not in name and "GTX 16" not in name.upper()
