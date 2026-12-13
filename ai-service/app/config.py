"""Environment-based configuration for the AI service.

All values come from environment variables so that no secret or
deployment-specific value is ever committed to source control.
Limits are frozen per PRD section 21 and documented in docs/ARCHITECTURE.md.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

SERVICE_NAME = "truthlens-ai-service"
SERVICE_VERSION = "0.2.0"

INFERENCE_MODES = ("none", "mock", "model")


def _int_env(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ValueError(f"Environment variable {name} must be an integer, got {raw!r}") from exc


@dataclass(frozen=True)
class Settings:
    log_level: str
    # Shared secret for Java -> Python calls on /internal/*. Empty disables the check
    # and is only acceptable for local development.
    internal_api_token: str
    temp_dir: str
    max_upload_mb: int
    # "none": no model, inference requests fail with MODEL_NOT_AVAILABLE.
    # "mock": deterministic placeholder values, always labelled MOCK. Never a real detection.
    # "model": the trained hybrid checkpoint in model_dir (MODEL_NOT_AVAILABLE if it is missing).
    inference_mode: str
    model_dir: str
    face_model_path: str  # optional YuNet ONNX file; empty = bundled Haar cascade
    device: str  # "" = auto (CUDA when available)
    max_image_pixels: int
    max_video_seconds: int
    video_sample_frames: int
    max_pdf_pages_analysed: int
    pdf_render_dpi: int
    max_render_pixels: int
    request_timeout_seconds: int
    max_explained_items: int  # how many most-suspicious scored items get heat maps (0 = none)
    max_concurrent_jobs: int
    seam_analysis: bool = True  # face/neck seam analysis (pasted-face indicators); AI_SEAM_ANALYSIS=0 switches it off

    @classmethod
    def from_env(cls) -> "Settings":
        mode = os.environ.get("AI_INFERENCE_MODE", "none").strip().lower()
        if mode not in INFERENCE_MODES:
            raise ValueError(f"AI_INFERENCE_MODE must be one of {INFERENCE_MODES}, got {mode!r}")
        return cls(
            log_level=os.environ.get("AI_LOG_LEVEL", "INFO").upper(),
            internal_api_token=os.environ.get("AI_INTERNAL_API_TOKEN", ""),
            temp_dir=os.environ.get("AI_TEMP_DIR", ""),
            max_upload_mb=_int_env("AI_MAX_UPLOAD_MB", 100),
            inference_mode=mode,
            model_dir=os.environ.get("AI_MODEL_DIR", "models"),
            face_model_path=os.environ.get("AI_FACE_MODEL", ""),
            device=os.environ.get("AI_DEVICE", "").strip().lower(),
            max_image_pixels=_int_env("AI_MAX_IMAGE_PIXELS", 50_000_000),
            max_video_seconds=_int_env("AI_MAX_VIDEO_SECONDS", 120),
            video_sample_frames=_int_env("AI_VIDEO_SAMPLE_FRAMES", 16),
            max_pdf_pages_analysed=_int_env("AI_MAX_PDF_PAGES", 10),
            pdf_render_dpi=_int_env("AI_PDF_DPI", 100),
            max_render_pixels=_int_env("AI_MAX_RENDER_PIXELS", 25_000_000),
            request_timeout_seconds=_int_env("AI_REQUEST_TIMEOUT_SECONDS", 120),
            max_explained_items=_int_env("AI_MAX_EXPLAINED", 3),
            max_concurrent_jobs=_int_env("AI_MAX_CONCURRENT_JOBS", 2),
            seam_analysis=os.environ.get("AI_SEAM_ANALYSIS", "1").strip().lower() not in ("0", "false", "no", "off"),
        )


def get_settings() -> Settings:
    return Settings.from_env()
