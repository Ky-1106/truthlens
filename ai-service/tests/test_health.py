import pytest
from fastapi.testclient import TestClient

from app.config import Settings, _int_env
from app.main import create_app


def test_health_defaults_report_no_model(monkeypatch):
    monkeypatch.delenv("AI_INFERENCE_MODE", raising=False)
    body = TestClient(create_app()).get("/health").json()
    assert body["status"] == "UP"
    assert body["service"] == "truthlens-ai-service"
    assert body["modelLoaded"] is False
    assert body["inferenceMode"] == "NONE"


def test_settings_defaults(monkeypatch):
    for name in ("AI_LOG_LEVEL", "AI_INTERNAL_API_TOKEN", "AI_TEMP_DIR", "AI_MAX_UPLOAD_MB", "AI_INFERENCE_MODE"):
        monkeypatch.delenv(name, raising=False)
    settings = Settings.from_env()
    assert settings.log_level == "INFO"
    assert settings.max_upload_mb == 100
    assert settings.internal_api_token == ""
    assert settings.inference_mode == "none"  # safe default: no inference without explicit opt-in


def test_invalid_integer_env_is_rejected(monkeypatch):
    monkeypatch.setenv("AI_MAX_UPLOAD_MB", "abc")
    with pytest.raises(ValueError):
        _int_env("AI_MAX_UPLOAD_MB", 1)


def test_invalid_inference_mode_is_rejected(monkeypatch):
    monkeypatch.setenv("AI_INFERENCE_MODE", "real")
    with pytest.raises(ValueError):
        Settings.from_env()
