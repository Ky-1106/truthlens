"""Identify media by file signature. Names and client-declared types are never trusted."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from app.errors import unsupported_media

_SUPPORTED = "JPEG, PNG and WEBP images, MP4 and WEBM videos, and PDFs"


def detect_media_type(path: Path) -> str:
    """Return IMAGE, VIDEO or PDF, or raise UNSUPPORTED_MEDIA_TYPE (GIF is out of scope for V1)."""
    with open(path, "rb") as f:
        head = f.read(16)
    kind = _classify(head)
    if kind is None:
        raise unsupported_media(f"Unsupported file. TruthLens analyses {_SUPPORTED}.")
    return kind


def _classify(h: bytes) -> Optional[str]:
    if h[:3] == b"\xff\xd8\xff" or h[:8] == b"\x89PNG\r\n\x1a\n":
        return "IMAGE"
    if h[:4] == b"RIFF" and h[8:12] == b"WEBP":
        return "IMAGE"
    if h[4:8] == b"ftyp" or h[:4] == b"\x1a\x45\xdf\xa3":
        return "VIDEO"
    if h[:5] == b"%PDF-":
        return "PDF"
    return None
