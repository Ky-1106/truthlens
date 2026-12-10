from __future__ import annotations

import logging
import threading
from pathlib import Path
from typing import Optional

from app.config import Settings
from app.errors import model_not_available
from app.models.base import DeepfakeModel
from app.models.mock import MockModel

log = logging.getLogger("truthlens.registry")

_lock = threading.Lock()
_cached: dict[tuple[str, str], Optional[DeepfakeModel]] = {}


def _load_trained(settings: Settings) -> Optional[DeepfakeModel]:
    """Load (once per model_dir/device) the trained model; None when it is unavailable."""
    key = (settings.model_dir, settings.device)
    with _lock:
        if key in _cached:
            return _cached[key]
        try:
            from app.models.hybrid_model import HybridModel, ModelFilesMissing  # imports torch lazily

            try:
                model: Optional[DeepfakeModel] = HybridModel(Path(settings.model_dir), settings.device or None)
            except ModelFilesMissing:
                log.warning("No trained model found in %s", settings.model_dir)
                model = None
        except Exception as exc:  # corrupt checkpoint, missing torch, out of memory ...
            log.error("Could not load the trained model (%s)", type(exc).__name__)
            model = None
        _cached[key] = model
        return model


def clear_cache() -> None:
    with _lock:
        _cached.clear()


def get_model(settings: Settings) -> DeepfakeModel:
    """Resolve the model for the configured mode, or raise MODEL_NOT_AVAILABLE."""
    if settings.inference_mode == "mock":
        return MockModel()
    if settings.inference_mode == "model":
        model = _load_trained(settings)
        if model is not None:
            return model
    raise model_not_available()


def model_loaded(settings: Settings) -> bool:
    """True only when a REAL trained model is loaded. The mock never counts."""
    return settings.inference_mode == "model" and _load_trained(settings) is not None
