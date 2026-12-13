"""PasteNet plumbing (random weights; the trained detector's accuracy is measured by training/paste_net.py)."""
import json

import numpy as np
import torch

from app.forensics import paste_net as pn


def _install(tmp_path, threshold=0.5):
    net = pn.PasteNet(pretrained=False)
    torch.save(net.state_dict(), tmp_path / "paste_net.pt")
    (tmp_path / "paste_net.json").write_text(json.dumps({"threshold": threshold, "version": "test"}), encoding="utf-8")


def test_missing_files_mean_no_detector(tmp_path):
    assert pn.load_detector(torch.device("cpu"), tmp_path) is None


def test_detector_returns_probabilities_and_maps_in_range(tmp_path):
    _install(tmp_path, 0.42)
    det = pn.load_detector(torch.device("cpu"), tmp_path)
    assert det is not None and det.threshold == 0.42 and det.version == "test"
    crops = [np.random.default_rng(i).integers(0, 255, (224, 224, 3), dtype=np.uint8) for i in range(3)]
    scores, maps = det.predict(crops)
    assert scores.shape == (3,) and maps.shape == (3, 224, 224)
    assert 0 <= scores.min() and scores.max() <= 1 and 0 <= maps.min() and maps.max() <= 1


def test_crop_geometry_matches_the_seam_module():
    from app.forensics.seam import head_neck_crop
    from app.media.faces import FaceBox
    from PIL import Image

    img = Image.new("RGB", (640, 480), (120, 90, 70))
    left, top, side = pn.crop_box((200, 100, 160, 160), (480, 640, 3))
    _, (l2, t2, s2) = head_neck_crop(img, FaceBox(200, 100, 160, 160, 1.0))
    assert abs(left - l2) < 1e-6 and abs(top - t2) < 1e-6 and abs(side - s2) < 1e-6
    assert pn.crop_to(np.zeros((480, 640, 3), np.uint8), left, top, side).shape == (224, 224, 3)


class _StubDetector:
    threshold = 0.5
    strong_threshold = 0.9

    def __init__(self, score):
        self.score = score

    def predict(self, crops):
        return np.full(len(crops), self.score, np.float32), np.full((len(crops), 224, 224), 0.8, np.float32)


def _run_seam(monkeypatch, score):
    import dataclasses

    from PIL import Image

    from app.config import Settings
    from app.inference import pipeline
    from app.media.faces import FaceBox
    from app.schemas import ItemResult

    monkeypatch.setattr(pn, "load_detector", lambda device, directory=pn.MODEL_DIR: _StubDetector(score))
    img = Image.new("RGB", (400, 420), (40, 60, 90))  # no visible neck: the rule-based check cannot assess it
    items = [ItemResult(sequenceNumber=0, truthScore=90.0, confidence=0.9, predictedClass="REAL_LIKE")]
    settings = dataclasses.replace(Settings.from_env(), max_explained_items=3)
    result = pipeline._seam([img], [FaceBox(120, 60, 160, 160, 1.0)], [0], items, settings, model=None)
    return result[0], items[0]


def test_learned_detector_flags_when_the_rules_cannot_assess_the_neck(monkeypatch):
    combined, item = _run_seam(monkeypatch, 0.97)
    assert combined.assessable and combined.flagged
    assert item.seam.learnedScore == 0.97 and item.seam.flagged
    assert item.explanation is not None and item.explanation.seamImage  # learned seam map attached
    assert combined.strong  # 0.97 is above the strong threshold


def test_moderate_learned_score_flags_but_is_not_strong(monkeypatch):
    combined, _ = _run_seam(monkeypatch, 0.6)
    assert combined.flagged and not combined.strong


def test_learned_detector_below_threshold_does_not_flag(monkeypatch):
    combined, item = _run_seam(monkeypatch, 0.1)
    assert combined.assessable and not combined.flagged
    assert item.explanation is None
