"""Turn heat maps into overlay images (PNG, base64) for the extension."""

from __future__ import annotations

import base64
import io

import cv2
import numpy as np
from PIL import Image

OVERLAY_ALPHA = 0.45


def overlay(face: Image.Image, heat: np.ndarray, alpha: float = OVERLAY_ALPHA) -> Image.Image:
    """Blend a [0,1] heat map (H, W) onto an RGB face crop using the JET colour map."""
    base = np.asarray(face.convert("RGB"))
    h, w = base.shape[:2]
    heat8 = np.clip(heat * 255.0, 0, 255).astype(np.uint8)
    if heat8.shape != (h, w):
        heat8 = cv2.resize(heat8, (w, h), interpolation=cv2.INTER_LINEAR)
    colour = cv2.cvtColor(cv2.applyColorMap(heat8, cv2.COLORMAP_JET), cv2.COLOR_BGR2RGB)
    blended = ((1.0 - alpha) * base + alpha * colour).astype(np.uint8)
    return Image.fromarray(blended)


def png_base64(img: Image.Image) -> str:
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="PNG", optimize=True)
    return base64.b64encode(buf.getvalue()).decode("ascii")
