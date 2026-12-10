"""Model input preprocessing: RGB, aspect-preserving resize + center crop, ImageNet normalisation.

The face-crop vs full-frame decision is frozen in Phase 3 (PRD section 21). Until then only the
full-frame path exists, and the version string records exactly what was applied.
"""

from __future__ import annotations

import numpy as np
from PIL import Image

PREPROCESSING_VERSION = "full-frame-224-imagenet-v0"
INPUT_SIZE = 224
_MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32).reshape(3, 1, 1)
_STD = np.array([0.229, 0.224, 0.225], dtype=np.float32).reshape(3, 1, 1)


def preprocess_image(img: Image.Image, center_crop: bool = True) -> np.ndarray:
    """Return a float32 array of shape (3, 224, 224).

    ``center_crop=True`` (photos, video frames): aspect-preserving resize + center crop.
    ``center_crop=False`` (PDF pages): the whole page is resized to 224x224 so no content is
    discarded; a center crop would drop most of a tall document page.
    """
    img = img.convert("RGB")
    if center_crop:
        w, h = img.size
        scale = INPUT_SIZE / min(w, h)
        nw, nh = max(INPUT_SIZE, round(w * scale)), max(INPUT_SIZE, round(h * scale))
        img = img.resize((nw, nh), Image.Resampling.BICUBIC)
        left, top = (nw - INPUT_SIZE) // 2, (nh - INPUT_SIZE) // 2
        img = img.crop((left, top, left + INPUT_SIZE, top + INPUT_SIZE))
    else:
        img = img.resize((INPUT_SIZE, INPUT_SIZE), Image.Resampling.BICUBIC)
    arr = np.asarray(img, dtype=np.float32).transpose(2, 0, 1) / 255.0
    return (arr - _MEAN) / _STD
