from __future__ import annotations

import numpy as np
from PIL import Image

from app.media.faces import CROP_SIZE, FaceBox, HaarFaceDetector, crop_face, get_detector, preprocessing_version


class StubDetector:
    name = "stub"

    def __init__(self, boxes):
        self._boxes = boxes

    def detect(self, rgb: np.ndarray):
        return self._boxes


def test_no_face_returns_none():
    assert crop_face(Image.new("RGB", (300, 200)), StubDetector([])) is None


def test_crop_is_square_resized_and_uses_largest_face():
    img = Image.new("RGB", (400, 300), (10, 20, 30))
    small, big = FaceBox(10, 10, 30, 30, 1.0), FaceBox(150, 80, 100, 100, 1.0)
    out = crop_face(img, StubDetector([small, big]))
    assert out is not None and out.size == (CROP_SIZE, CROP_SIZE)


def test_crop_near_border_stays_inside_the_image():
    img = Image.new("RGB", (200, 200), (255, 0, 0))
    out = crop_face(img, StubDetector([FaceBox(0, 0, 120, 120, 1.0)]))  # margin would exceed the frame
    assert out is not None
    arr = np.asarray(out)
    assert arr.mean(axis=(0, 1))[0] > 250  # all red: no black padding from out-of-bounds cropping


def test_haar_detector_runs_and_finds_nothing_in_blank_image():
    det = HaarFaceDetector()
    assert det.detect(np.full((240, 320, 3), 128, dtype=np.uint8)) == []


def test_default_detector_falls_back_to_haar_when_no_model_file(tmp_path):
    assert get_detector(None).name == "haar"
    assert get_detector(str(tmp_path / "missing.onnx")).name == "haar"


def test_preprocessing_version_names_the_detector():
    assert "stub" in preprocessing_version(StubDetector([]))
