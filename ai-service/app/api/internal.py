"""Internal Java -> Python API. Never exposed to the public internet."""

from __future__ import annotations

import hmac
import logging
import threading
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, Header, UploadFile

from app.config import Settings, get_settings
from app.errors import invalid_request, service_busy, unauthorized, unsupported_media
from app.inference.pipeline import analyse
from app.media.sniff import detect_media_type
from app.media.storage import saved_upload
from app.models.registry import get_model
from app.schemas import InferenceResponse

log = logging.getLogger("truthlens.inference")
router = APIRouter(prefix="/internal/v1", tags=["internal"])

_slots: Optional[threading.BoundedSemaphore] = None
_slots_size = 0
_slots_lock = threading.Lock()


def _semaphore(settings: Settings) -> threading.BoundedSemaphore:
    """Bound concurrent jobs so heavy media cannot exhaust the machine."""
    global _slots, _slots_size
    with _slots_lock:
        if _slots is None or _slots_size != settings.max_concurrent_jobs:
            _slots = threading.BoundedSemaphore(settings.max_concurrent_jobs)
            _slots_size = settings.max_concurrent_jobs
        return _slots


def require_internal_token(
    x_internal_token: Optional[str] = Header(default=None),
    settings: Settings = Depends(get_settings),
) -> None:
    expected = settings.internal_api_token
    if not expected:
        return  # auth disabled: local development only
    if not x_internal_token or not hmac.compare_digest(x_internal_token, expected):
        raise unauthorized()


@router.post("/inference", response_model=InferenceResponse, dependencies=[Depends(require_internal_token)])
def inference(
    file: UploadFile = File(...),
    mediaType: str = Form(...),
    x_request_id: Optional[str] = Header(default=None),
    settings: Settings = Depends(get_settings),
) -> InferenceResponse:
    declared = mediaType.strip().upper()
    if declared not in ("IMAGE", "VIDEO", "PDF"):
        raise invalid_request("mediaType must be IMAGE, VIDEO or PDF.")

    model = get_model(settings)  # fails fast with MODEL_NOT_AVAILABLE before any heavy work

    slots = _semaphore(settings)
    if not slots.acquire(timeout=5):
        raise service_busy()
    try:
        with saved_upload(file.file, settings) as path:
            actual = detect_media_type(path)
            if actual != declared:
                raise unsupported_media("The file content does not match the declared media type.")
            result = analyse(path, actual, model, settings)
        # Log metadata only, never media content or file names.
        log.info("inference ok request=%s type=%s items=%d ms=%d mode=%s", x_request_id, actual,
                 len(result.items), result.processingMs, result.inferenceMode)
        return result
    finally:
        slots.release()
