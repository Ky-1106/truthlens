"""Grad-CAM and attention rollout. Random-weight model: these tests check correctness of the methods and
their side effects, not that heat maps are meaningful (that is checked on the trained model separately)."""

from __future__ import annotations

import base64
import io

import numpy as np
import pytest

torch = pytest.importorskip("torch")
pytest.importorskip("timm")

from PIL import Image  # noqa: E402

from app.explainability.attention import attention_rollout, rollout_from_maps  # noqa: E402
from app.explainability.gradcam import gradcam, normalise_maps  # noqa: E402
from app.explainability.render import overlay, png_base64  # noqa: E402
from app.media.faces import FaceBox  # noqa: E402
from tests.conftest import make_image_bytes  # noqa: E402
from tests.test_hybrid_model import StubDetector, api, model_dir, net, post  # noqa: E402,F401


def x_batch(n=2, seed=0):
    return torch.from_numpy(np.random.default_rng(seed).normal(size=(n, 3, 224, 224)).astype(np.float32))


# ---- normalisation ---------------------------------------------------------------------------

def test_normalise_scales_to_unit_range_and_flat_maps_become_zero():
    m = torch.tensor([[[1.0, 3.0], [5.0, 9.0]], [[2.0, 2.0], [2.0, 2.0]]])
    out = normalise_maps(m)
    assert out[0].min() == 0.0 and out[0].max() == 1.0
    assert torch.count_nonzero(out[1]) == 0  # a flat map must not invent structure


# ---- Grad-CAM --------------------------------------------------------------------------------

def test_gradcam_shape_range_and_determinism(net):
    x = x_batch()
    a, b = gradcam(net, x), gradcam(net, x)
    assert a.shape == (2, 224, 224)
    assert torch.isfinite(a).all() and a.min() >= 0.0 and a.max() <= 1.0
    assert torch.equal(a, b)
    assert not torch.equal(a[0], a[1])  # different inputs, different maps


def test_gradcam_has_no_side_effects_on_the_model(net):
    net.train()
    before = {n: p.detach().clone() for n, p in net.named_parameters()}
    gradcam(net, x_batch(1))
    assert net.training is True  # training flag restored
    assert all(p.grad is None for p in net.parameters())  # nothing accumulated
    assert all(torch.equal(p, before[n]) for n, p in net.named_parameters())
    net.eval()


# ---- attention rollout -----------------------------------------------------------------------

def test_rollout_known_answer_cls_attends_to_one_patch():
    """CLS (token 0) attends only to patch 5 in both layers: patch 5 must dominate the rollout."""
    n = 1 + 16  # CLS + 4x4 patches
    layer = torch.full((1, 2, n, n), 1.0 / n)
    layer[:, :, 0, :] = 0.0
    layer[:, :, 0, 1 + 5] = 1.0
    out = rollout_from_maps([layer.clone(), layer.clone()])
    assert out.shape == (1, 16)
    assert int(out[0].argmax()) == 5
    assert out[0, 5] > 3 * out[0][torch.arange(16) != 5].max()


def test_rollout_of_identity_attention_is_uninformative():
    n = 1 + 16
    ident = torch.eye(n).expand(1, 2, n, n).clone()
    out = rollout_from_maps([ident, ident])
    assert torch.count_nonzero(out) == 0  # CLS only attends to itself: no patch evidence


def test_attention_rollout_shape_range_and_restores_model(net):
    x = x_batch()
    flags = [blk.attn.fused_attn for blk in net.vit.blocks]
    with torch.no_grad():
        logits_before = net(x)
    heat = attention_rollout(net, x)
    with torch.no_grad():
        logits_after = net(x)

    assert heat.shape == (2, 224, 224)
    assert torch.isfinite(heat).all() and heat.min() >= 0.0 and heat.max() <= 1.0
    assert [blk.attn.fused_attn for blk in net.vit.blocks] == flags  # fused attention restored
    assert all(len(blk.attn.attn_drop._forward_hooks) == 0 for blk in net.vit.blocks)  # hooks removed
    assert torch.allclose(logits_before, logits_after, atol=1e-5)  # explaining never changes predictions


# ---- rendering -------------------------------------------------------------------------------

def test_overlay_and_png_base64_roundtrip():
    face = Image.new("RGB", (224, 224), (120, 120, 120))
    heat = np.zeros((224, 224), dtype=np.float32)
    heat[:, 112:] = 1.0
    out = overlay(face, heat)
    arr = np.asarray(out)
    assert out.size == (224, 224)
    assert not np.array_equal(arr[:, :100], arr[:, 124:])  # hot half differs from cold half
    # cold half is a blend of the face and the blue end of the colour map: still a valid RGB image
    assert arr.dtype == np.uint8 and arr.shape == (224, 224, 3)
    decoded = Image.open(io.BytesIO(base64.b64decode(png_base64(out))))
    assert decoded.format == "PNG" and decoded.size == (224, 224)


# ---- through the API (MODEL mode, stub face detector) ----------------------------------------

def test_api_attaches_valid_explanations_to_a_scored_image(api, monkeypatch):
    monkeypatch.setattr("app.inference.pipeline._detector", lambda p: StubDetector([FaceBox(40, 20, 200, 200, 1.0)]))
    body = post(api, make_image_bytes("PNG", (320, 240)), "IMAGE").json()
    exp = body["items"][0]["explanation"]
    assert exp is not None
    for key in ("faceImage", "gradcam", "attention"):
        img = Image.open(io.BytesIO(base64.b64decode(exp[key])))
        assert img.format == "PNG" and img.size == (224, 224)
    assert exp["gradcam"] != exp["faceImage"] and exp["attention"] != exp["gradcam"]
    assert "not proof of manipulation" in body["explanationNotice"]
    assert "EfficientNet" in body["explanationNotice"] and "ViT" in body["explanationNotice"]


def test_api_explains_only_the_most_suspicious_frames(api, monkeypatch, tmp_path):
    from tests.conftest import make_video

    monkeypatch.setattr("app.inference.pipeline._detector", lambda p: StubDetector([FaceBox(8, 6, 40, 34, 1.0)]))
    monkeypatch.setenv("AI_MAX_EXPLAINED", "2")
    path = tmp_path / "v.mp4"
    assert make_video(path, frames=30, fps=10)
    body = post(api, path.read_bytes(), "VIDEO").json()
    scored = [it for it in body["items"] if it["truthScore"] is not None]
    explained = [it for it in scored if it["explanation"]]
    assert len(explained) == 2 and len(scored) > 2
    cutoff = max(it["truthScore"] for it in explained)
    assert all(it["truthScore"] >= cutoff for it in scored if not it["explanation"])  # lowest scores are explained


def test_api_can_disable_explanations(api, monkeypatch):
    monkeypatch.setattr("app.inference.pipeline._detector", lambda p: StubDetector([FaceBox(40, 20, 200, 200, 1.0)]))
    monkeypatch.setenv("AI_MAX_EXPLAINED", "0")
    body = post(api, make_image_bytes("PNG", (320, 240)), "IMAGE").json()
    assert body["items"][0]["explanation"] is None and body["explanationNotice"] is None


def test_unscored_items_never_get_explanations(api, monkeypatch):
    monkeypatch.setattr("app.inference.pipeline._detector", lambda p: StubDetector([]))
    body = post(api, make_image_bytes("PNG"), "IMAGE").json()
    assert body["items"][0]["explanation"] is None


def test_mock_mode_never_produces_heat_maps(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient

    from app.main import create_app

    monkeypatch.setenv("AI_INFERENCE_MODE", "mock")
    monkeypatch.setenv("AI_TEMP_DIR", str(tmp_path))
    body = post(TestClient(create_app()), make_image_bytes("PNG"), "IMAGE").json()
    assert body["items"][0]["explanation"] is None and body["explanationNotice"] is None
