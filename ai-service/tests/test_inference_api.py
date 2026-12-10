from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import create_app


@pytest.fixture
def mock_env(monkeypatch, tmp_path):
    monkeypatch.setenv("AI_INFERENCE_MODE", "mock")
    monkeypatch.setenv("AI_TEMP_DIR", str(tmp_path / "ai-tmp"))
    monkeypatch.setenv("AI_MAX_UPLOAD_MB", "5")
    monkeypatch.delenv("AI_INTERNAL_API_TOKEN", raising=False)
    return tmp_path / "ai-tmp"


@pytest.fixture
def client(mock_env):
    return TestClient(create_app(), raise_server_exceptions=False)


def post(client, data: bytes, media_type: str, name: str = "f.bin", **kw):
    return client.post("/internal/v1/inference", files={"file": (name, data)}, data={"mediaType": media_type}, **kw)


def leftover_files(tmp: Path) -> list[Path]:
    return list(tmp.glob("*")) if tmp.exists() else []


def test_image_returns_clearly_labelled_mock_result(client, png_bytes, mock_env):
    r = post(client, png_bytes, "IMAGE")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["inferenceMode"] == "MOCK"
    assert "NOT A REAL MODEL" in body["modelVersion"]
    assert body["notice"].startswith("MOCK RESULT")
    assert body["aggregate"]["predictedClass"] == "INCONCLUSIVE"
    assert body["aggregate"]["confidence"] == 0.0
    assert body["aggregate"]["riskBand"] is None
    assert body["coverage"] == {"unit": "image", "analysed": 1, "total": 1, "scored": 1,
                                  "durationSeconds": None,
                                  "sampling": "single image, full frame"}
    assert len(body["items"]) == 1 and 0 <= body["items"][0]["truthScore"] <= 100
    assert leftover_files(mock_env) == []  # temp file deleted


def test_mock_is_deterministic_for_same_input(client, png_bytes):
    a = post(client, png_bytes, "IMAGE").json()["aggregate"]["truthScore"]
    b = post(client, png_bytes, "IMAGE").json()["aggregate"]["truthScore"]
    assert a == b


def test_video_returns_timestamped_frames_and_coverage(client, mp4_bytes, mock_env):
    r = post(client, mp4_bytes, "VIDEO")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["coverage"]["unit"] == "frames"
    assert body["coverage"]["total"] == 30  # fixture video has 30 frames
    assert body["coverage"]["durationSeconds"] == pytest.approx(3.0, abs=0.01)  # 30 frames at 10 fps
    assert body["coverage"]["analysed"] == len(body["items"]) == 16  # bounded sample, not every frame
    assert all(it["timestampSeconds"] is not None for it in body["items"])
    assert body["aggregate"]["maxRiskSequenceNumber"] in [it["sequenceNumber"] for it in body["items"]]
    assert leftover_files(mock_env) == []


def test_pdf_returns_page_level_results(client, pdf_bytes):
    r = post(client, pdf_bytes, "PDF")
    assert r.status_code == 200, r.text
    body = r.json()
    assert [it["pageNumber"] for it in body["items"]] == [1, 2, 3]
    assert body["coverage"]["total"] == 3
    assert body["coverage"]["durationSeconds"] is None  # only videos have a duration


def test_different_pdf_pages_produce_different_model_inputs(client, pdf_bytes):
    """Regression: a center crop used to discard the text and made every page identical."""
    scores = {it["truthScore"] for it in post(client, pdf_bytes, "PDF").json()["items"]}
    assert len(scores) > 1


def test_aggregate_is_mean_of_items(client, pdf_bytes):
    body = post(client, pdf_bytes, "PDF").json()
    mean = sum(it["truthScore"] for it in body["items"]) / len(body["items"])
    assert body["aggregate"]["truthScore"] == pytest.approx(mean, abs=0.01)


def test_no_model_configured_never_returns_a_result(monkeypatch, tmp_path, png_bytes):
    monkeypatch.setenv("AI_INFERENCE_MODE", "none")
    monkeypatch.setenv("AI_TEMP_DIR", str(tmp_path))
    r = post(TestClient(create_app(), raise_server_exceptions=False), png_bytes, "IMAGE")
    assert r.status_code == 503
    assert r.json()["code"] == "MODEL_NOT_AVAILABLE"


def test_declared_type_must_match_content(client, png_bytes):
    r = post(client, png_bytes, "PDF")
    assert r.status_code == 415 and r.json()["code"] == "UNSUPPORTED_MEDIA_TYPE"


def test_gif_is_rejected(client):
    r = post(client, b"GIF89a" + b"\0" * 100, "IMAGE")
    assert r.status_code == 415


def test_corrupted_image_is_422(client, png_bytes):
    r = post(client, png_bytes[: len(png_bytes) // 2], "IMAGE")
    assert r.status_code == 422 and r.json()["code"] == "CORRUPTED_MEDIA"


def test_invalid_or_missing_fields_are_400(client, png_bytes):
    assert post(client, png_bytes, "AUDIO").status_code == 400
    assert client.post("/internal/v1/inference", data={"mediaType": "IMAGE"}).status_code == 400


def test_oversized_upload_is_413_and_cleaned_up(client, mock_env):
    big = b"%PDF-1.4" + b"0" * (6 * 1024 * 1024)
    r = post(client, big, "PDF")
    assert r.status_code == 413 and r.json()["code"] == "FILE_TOO_LARGE"
    assert leftover_files(mock_env) == []


def test_failure_still_cleans_temp_files(client, mock_env):
    post(client, b"%PDF-1.4\nnot really", "PDF")
    assert leftover_files(mock_env) == []


def test_internal_token_is_enforced_when_configured(monkeypatch, mock_env, png_bytes):
    monkeypatch.setenv("AI_INTERNAL_API_TOKEN", "s3cret")
    c = TestClient(create_app(), raise_server_exceptions=False)
    assert post(c, png_bytes, "IMAGE").status_code == 401
    assert post(c, png_bytes, "IMAGE", headers={"X-Internal-Token": "wrong"}).status_code == 401
    assert post(c, png_bytes, "IMAGE", headers={"X-Internal-Token": "s3cret"}).status_code == 200
    assert c.get("/health").status_code == 200  # health stays open for probes


def test_health_never_reports_mock_as_a_loaded_model(client):
    h = client.get("/health").json()
    assert h["inferenceMode"] == "MOCK"
    assert h["modelLoaded"] is False
