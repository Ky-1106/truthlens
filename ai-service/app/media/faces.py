"""Face detection adapter and the face-crop preprocessing shared by training and inference.

The PRD (section 7.1) requires a detector adapter so no single detector is hard-coded. Two
implementations exist: OpenCV YuNet (accurate, needs the small ONNX file from opencv_zoo, set
AI_FACE_MODEL) and the Haar cascade bundled with OpenCV (works offline, weaker). Face crops are
for visual analysis only; no identity recognition is performed (PRD section 13).
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Protocol

import cv2
import numpy as np
from PIL import Image

CROP_SIZE = 224
CROP_MARGIN = 1.3  # square box side = margin * max(face width, face height)
_MAX_DETECT_SIDE = 960  # detect on a downscaled copy for speed


@dataclass(frozen=True)
class FaceBox:
    x: float
    y: float
    w: float
    h: float
    score: float


class FaceDetector(Protocol):
    name: str

    def detect(self, rgb: np.ndarray) -> list[FaceBox]: ...


class HaarFaceDetector:
    name = "haar"

    def __init__(self) -> None:
        path = os.path.join(cv2.data.haarcascades, "haarcascade_frontalface_default.xml")
        self._cascade = cv2.CascadeClassifier(path)
        if self._cascade.empty():
            raise RuntimeError("Could not load the bundled Haar cascade")

    def detect(self, rgb: np.ndarray) -> list[FaceBox]:
        gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
        scale = min(1.0, _MAX_DETECT_SIDE / max(gray.shape))
        if scale < 1.0:
            gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        found = self._cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=5,
                                               minSize=(max(24, int(40 * scale)),) * 2)
        return [FaceBox(x / scale, y / scale, w / scale, h / scale, 1.0) for (x, y, w, h) in found]


class YuNetFaceDetector:
    name = "yunet"

    def __init__(self, model_path: str) -> None:
        self._model_path = model_path
        self._det = cv2.FaceDetectorYN.create(model_path, "", (320, 320), score_threshold=0.7)

    def detect(self, rgb: np.ndarray) -> list[FaceBox]:
        bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
        h, w = bgr.shape[:2]
        scale = min(1.0, _MAX_DETECT_SIDE / max(h, w))
        if scale < 1.0:
            bgr = cv2.resize(bgr, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        self._det.setInputSize((bgr.shape[1], bgr.shape[0]))
        _, faces = self._det.detect(bgr)
        if faces is None:
            return []
        return [FaceBox(f[0] / scale, f[1] / scale, f[2] / scale, f[3] / scale, float(f[14])) for f in faces]


def get_detector(model_path: Optional[str] = None) -> FaceDetector:
    """YuNet when its ONNX file is configured and present, otherwise the bundled Haar cascade."""
    if model_path and Path(model_path).is_file():
        return YuNetFaceDetector(model_path)
    return HaarFaceDetector()


def largest_face(img: Image.Image, detector: FaceDetector) -> Optional[FaceBox]:
    """The largest detected face in the full image (original pixel coordinates), or None."""
    boxes = detector.detect(np.asarray(img.convert("RGB")))
    return max(boxes, key=lambda b: b.w * b.h) if boxes else None


def crop_face(img: Image.Image, detector: FaceDetector, size: int = CROP_SIZE) -> Optional[Image.Image]:
    """Crop the largest detected face (square, with margin) and resize; None when no face is found."""
    face = largest_face(img, detector)
    return None if face is None else crop_from_box(img, face, size)


def crop_from_box(img: Image.Image, face: FaceBox, size: int = CROP_SIZE) -> Image.Image:
    """Square crop around an already detected face (margin CROP_MARGIN), resized to ``size``."""
    side = max(face.w, face.h) * CROP_MARGIN
    cx, cy = face.x + face.w / 2, face.y + face.h / 2
    w, h = img.size
    side = min(side, float(min(h, w)))
    left = min(max(cx - side / 2, 0.0), w - side)
    top = min(max(cy - side / 2, 0.0), h - side)
    box = (round(left), round(top), round(left + side), round(top + side))
    return img.convert("RGB").crop(box).resize((size, size), Image.Resampling.BICUBIC)


def preprocessing_version(detector: FaceDetector) -> str:
    """Recorded with every result and checkpoint; changes whenever the crop recipe changes."""
    return f"face-crop-{detector.name}-m{CROP_MARGIN}-{CROP_SIZE}-imagenet-v1"
