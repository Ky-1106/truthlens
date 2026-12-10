"""Temporary storage for uploads. Files get random names and are always deleted."""

from __future__ import annotations

import os
import tempfile
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import BinaryIO, Iterator

from app.config import Settings
from app.errors import file_too_large

_CHUNK = 1024 * 1024


def temp_root(settings: Settings) -> Path:
    root = Path(settings.temp_dir) if settings.temp_dir else Path(tempfile.gettempdir()) / "truthlens-ai"
    root.mkdir(parents=True, exist_ok=True)
    return root


@contextmanager
def saved_upload(stream: BinaryIO, settings: Settings) -> Iterator[Path]:
    """Copy an upload to a randomly named temp file (size-capped), and delete it afterwards."""
    limit = settings.max_upload_mb * 1024 * 1024
    path = temp_root(settings) / f"{uuid.uuid4().hex}.bin"
    try:
        written = 0
        with open(path, "wb") as out:
            while chunk := stream.read(_CHUNK):
                written += len(chunk)
                if written > limit:
                    raise file_too_large(f"The file is larger than {settings.max_upload_mb} MB.")
                out.write(chunk)
        yield path
    finally:
        try:
            os.remove(path)
        except FileNotFoundError:
            pass
