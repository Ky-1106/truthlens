from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends

from app.config import SERVICE_NAME, SERVICE_VERSION, Settings, get_settings
from app.models.registry import model_loaded

router = APIRouter(tags=["health"])


@router.get("/health", summary="Liveness / readiness of the AI service")
def health(settings: Settings = Depends(get_settings)) -> dict:
    """``modelLoaded`` is True only for a real trained model. ``inferenceMode`` is NONE, MOCK or MODEL,
    so callers can never mistake the mock for real inference."""
    loaded = model_loaded(settings)
    if loaded:
        mode = "MODEL"
    else:
        mode = "MOCK" if settings.inference_mode == "mock" else "NONE"
    return {
        "status": "UP",
        "service": SERVICE_NAME,
        "version": SERVICE_VERSION,
        "modelLoaded": loaded,
        "inferenceMode": mode,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
