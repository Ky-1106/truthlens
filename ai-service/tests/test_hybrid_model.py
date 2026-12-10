"""Architecture, checkpoint loading and the MODEL inference path.

These tests use RANDOMLY INITIALISED weights (no download, no training). They verify plumbing,
shapes, freezing and honesty rules, not detection quality.
"""

from __future__ import annotations

import numpy as np
import pytest

torch = pytest.importorskip("torch")
pytest.importorskip("timm")

from fastapi.testclient import TestClient  # noqa: E402

from app.main import create_app  # noqa: E402
from app.media.faces import FaceBox  # noqa: E402
from app.models import registry  # noqa: E402
from app.models.calibration import Calibration  # noqa: E402
from app.models.hybrid import HybridDeepfakeNet  # noqa: E402
from tests.conftest import make_image_bytes, make_pdf_bytes  # noqa: E402


@pytest.fixture(scope="module")
def net() -> HybridDeepfakeNet:
    torch.manual_seed(0)
    return HybridDeepfakeNet(pretrained=False)


@pytest.fixture(scope="module")
def model_dir(tmp_path_factory, net) -> str:
    d = tmp_path_factory.mktemp("models")
    torch.save({"state_dict": net.state_dict(),
                "metadata": {"preprocessing_version": "test", "synthetic": True}}, d / "hybrid_best.pt")
    Calibration(temperature=1.5, t_low=0.3, t_high=0.7, ece_before=0.1, ece_after=0.05,
                val_samples=100).save(d / "calibration.json")
    return str(d)


class StubDetector:
    name = "stub"

    def __init__(self, boxes):
        self._boxes = boxes

    def detect(self, rgb):
        return self._boxes


@pytest.fixture
def api(monkeypatch, model_dir, tmp_path):
    monkeypatch.setenv("AI_INFERENCE_MODE", "model")
    monkeypatch.setenv("AI_MODEL_DIR", model_dir)
    monkeypatch.setenv("AI_DEVICE", "cpu")
    monkeypatch.setenv("AI_TEMP_DIR", str(tmp_path / "ai"))
    monkeypatch.setenv("AI_MAX_UPLOAD_MB", "5")
    monkeypatch.delenv("AI_INTERNAL_API_TOKEN", raising=False)
    registry.clear_cache()
    yield TestClient(create_app(), raise_server_exceptions=False)
    registry.clear_cache()


def post(client, data, media_type, name="f.bin"):
    return client.post("/internal/v1/inference", files={"file": (name, data)}, data={"mediaType": media_type})


# ---- architecture ---------------------------------------------------------------------------

def test_forward_returns_one_logit_per_item(net):
    net.eval()
    with torch.no_grad():
        assert net(torch.randn(2, 3, 224, 224)).shape == (2,)


def test_feature_dimensions_and_fusion(net):
    net.eval()
    x = torch.randn(2, 3, 224, 224)
    with torch.no_grad():
        local, glob = net.cnn_features(x), net.vit_features(x)
        assert local.shape == (2, 1280) and glob.shape == (2, 768)
        assert net.fuse(local, glob).shape == (2, 1024)  # two 512-d projections, concatenated


def test_freezing_stages():
    net = HybridDeepfakeNet(pretrained=False)
    total = sum(p.numel() for p in net.parameters())

    net.set_stage("head")
    assert net.backbone_parameters() == []
    head_trainable = sum(p.numel() for p in net.parameters() if p.requires_grad)
    assert 0 < head_trainable < total * 0.05  # only projections + MLP head

    net.set_stage("partial")
    partial_trainable = sum(p.numel() for p in net.parameters() if p.requires_grad)
    assert head_trainable < partial_trainable < total
    assert any(p.requires_grad for p in net.vit.blocks[-1].parameters())
    assert not any(p.requires_grad for p in net.vit.blocks[0].parameters())

    net.set_stage("full")
    assert all(p.requires_grad for p in net.parameters())
    with pytest.raises(ValueError):
        net.set_stage("bogus")


def test_cnn_batchnorm_statistics_stay_frozen_in_train_mode():
    net = HybridDeepfakeNet(pretrained=False)
    net.set_stage("partial")
    net.train()
    bns = [m for m in net.cnn.modules() if isinstance(m, torch.nn.modules.batchnorm._BatchNorm)]
    assert bns and all(not m.training for m in bns)


def test_one_training_step_updates_only_trainable_parameters():
    net = HybridDeepfakeNet(pretrained=False)
    net.set_stage("head")
    net.train()
    before = {n: p.detach().clone() for n, p in net.named_parameters()}
    opt = torch.optim.AdamW(net.head_parameters(), lr=1e-2)
    loss = torch.nn.functional.binary_cross_entropy_with_logits(net(torch.randn(4, 3, 224, 224)), torch.tensor([0., 1., 0., 1.]))
    loss.backward()
    opt.step()
    changed = {n for n, p in net.named_parameters() if not torch.equal(p, before[n])}
    assert changed and all(n.split(".")[0] in ("cnn_proj", "vit_proj", "head") for n in changed)


# ---- model loading and registry -------------------------------------------------------------

def test_missing_model_files_mean_model_not_available(monkeypatch, tmp_path):
    monkeypatch.setenv("AI_INFERENCE_MODE", "model")
    monkeypatch.setenv("AI_MODEL_DIR", str(tmp_path / "nothing"))
    monkeypatch.setenv("AI_DEVICE", "cpu")
    registry.clear_cache()
    c = TestClient(create_app(), raise_server_exceptions=False)
    r = post(c, make_image_bytes("PNG"), "IMAGE")
    assert r.status_code == 503 and r.json()["code"] == "MODEL_NOT_AVAILABLE"
    h = c.get("/health").json()
    assert h["modelLoaded"] is False and h["inferenceMode"] == "NONE"


def test_corrupt_checkpoint_is_reported_unavailable_not_a_crash(monkeypatch, tmp_path):
    (tmp_path / "hybrid_best.pt").write_bytes(b"not a checkpoint")
    Calibration(1.0, 0.3, 0.7, 0.1, 0.1, 1).save(tmp_path / "calibration.json")
    monkeypatch.setenv("AI_INFERENCE_MODE", "model")
    monkeypatch.setenv("AI_MODEL_DIR", str(tmp_path))
    registry.clear_cache()
    c = TestClient(create_app(), raise_server_exceptions=False)
    assert post(c, make_image_bytes("PNG"), "IMAGE").status_code == 503


def test_health_reports_a_loaded_real_model(api):
    h = api.get("/health").json()
    assert h["modelLoaded"] is True and h["inferenceMode"] == "MODEL"


# ---- MODEL inference path -------------------------------------------------------------------

def test_image_with_a_face_is_scored_with_calibrated_values(api, monkeypatch):
    monkeypatch.setattr("app.inference.pipeline._detector", lambda p: StubDetector([FaceBox(40, 20, 200, 200, 1.0)]))
    r = post(api, make_image_bytes("PNG", (320, 240)), "IMAGE")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["inferenceMode"] == "MODEL"
    assert body["modelVersion"].startswith("hybrid-effb0-vitb16-")
    assert "stub" in body["preprocessingVersion"]
    assert not body["notice"].startswith("MOCK")
    agg = body["aggregate"]
    assert 0 <= agg["truthScore"] <= 100 and 0.5 <= agg["confidence"] <= 1.0
    assert agg["predictedClass"] in ("REAL_LIKE", "MANIPULATED_LIKE", "INCONCLUSIVE")
    assert agg["riskBand"] in ("LOW", "MEDIUM", "HIGH")
    assert body["coverage"]["scored"] == 1


def test_image_without_a_face_is_inconclusive_with_no_score(api, monkeypatch):
    monkeypatch.setattr("app.inference.pipeline._detector", lambda p: StubDetector([]))
    body = post(api, make_image_bytes("PNG"), "IMAGE").json()
    assert body["aggregate"]["truthScore"] is None
    assert body["aggregate"]["predictedClass"] == "INCONCLUSIVE"
    assert body["aggregate"]["riskBand"] is None
    assert body["items"][0]["truthScore"] is None and "No face" in body["items"][0]["note"]
    assert body["coverage"]["scored"] == 0


def test_text_pdf_has_no_faces_so_nothing_is_scored(api):
    body = post(api, make_pdf_bytes(3), "PDF").json()  # real Haar detector on rendered text pages
    assert body["inferenceMode"] == "MODEL"
    assert body["aggregate"]["truthScore"] is None
    assert body["aggregate"]["predictedClass"] == "INCONCLUSIVE"
    assert [it["pageNumber"] for it in body["items"]] == [1, 2, 3]


def test_video_aggregate_uses_only_scored_frames(api, monkeypatch, tmp_path):
    from tests.conftest import make_video

    calls = {"n": 0}

    class Alternating:
        name = "alt"

        def detect(self, rgb):
            calls["n"] += 1
            return [FaceBox(8, 6, 40, 34, 1.0)] if calls["n"] % 2 else []

    monkeypatch.setattr("app.inference.pipeline._detector", lambda p: Alternating())
    path = tmp_path / "v.mp4"
    assert make_video(path, frames=30, fps=10)
    body = post(api, path.read_bytes(), "VIDEO").json()
    scored = [it for it in body["items"] if it["truthScore"] is not None]
    assert 0 < len(scored) < len(body["items"])
    assert body["coverage"]["scored"] == len(scored)
    mean = sum(it["truthScore"] for it in scored) / len(scored)
    assert body["aggregate"]["truthScore"] == pytest.approx(mean, abs=0.5)
    assert body["aggregate"]["maxRiskSequenceNumber"] in [it["sequenceNumber"] for it in scored]


def test_training_checkpoint_loads_with_safe_weights_only_loading(net, tmp_path):
    """Regression: metadata once held a TorchVersion object, which torch.load(weights_only=True) rejects."""
    import argparse
    from pathlib import Path

    from app.models.hybrid_model import CHECKPOINT_NAME
    from training.train import save_checkpoint

    args = argparse.Namespace(out_dir=tmp_path, dataset_name="x", seed=1, synthetic=True, trial=False,
                              frames_csv=Path("a.csv"))
    state = {"stage": "head", "epoch": 1, "val_auc": float("nan"),
             "preprocessing_version": "p", "manifest_sha256": "m"}
    save_checkpoint(net, args, state)

    loaded = torch.load(tmp_path / CHECKPOINT_NAME, map_location="cpu", weights_only=True)
    assert loaded["metadata"]["torch"] == str(torch.__version__)
    assert loaded["metadata"]["synthetic"] is True


def test_probabilities_are_deterministic_for_the_same_input(model_dir):
    from pathlib import Path

    from app.models.hybrid_model import HybridModel

    m = HybridModel(Path(model_dir), "cpu")
    x = np.random.default_rng(0).normal(size=(2, 3, 224, 224)).astype(np.float32)
    assert m.predict(x) == m.predict(x)
    assert all(0.0 <= p <= 1.0 for p in m.predict(x))


def test_precision_selection(monkeypatch):
    from app.models.precision import use_fp16

    assert use_fp16(torch.device("cpu")) is False  # CPU never uses fp16 autocast
    assert use_fp16(torch.device("cpu"), "fp16") is False
    monkeypatch.setenv("AI_PRECISION", "fp32")
    if torch.cuda.is_available():
        assert use_fp16(torch.device("cuda")) is False
        assert use_fp16(torch.device("cuda"), "fp16") is True  # explicit override wins
