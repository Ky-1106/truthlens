from __future__ import annotations

import dataclasses
import io
from pathlib import Path

import cv2
import pymupdf as fitz
import numpy as np
import pytest
from PIL import Image

from app.config import Settings


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    base = Settings.from_env()
    return dataclasses.replace(base, temp_dir=str(tmp_path / "tmp"), inference_mode="mock",
                               internal_api_token="", max_upload_mb=5)


def make_image_bytes(fmt: str = "PNG", size: tuple[int, int] = (320, 240)) -> bytes:
    rng = np.random.default_rng(1)
    arr = rng.integers(0, 255, (size[1], size[0], 3), dtype=np.uint8)
    buf = io.BytesIO()
    Image.fromarray(arr).save(buf, fmt)
    return buf.getvalue()


def make_video(path: Path, frames: int = 30, fps: int = 10, size: tuple[int, int] = (64, 48),
               fourcc: str = "mp4v") -> bool:
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*fourcc), fps, size)
    if not writer.isOpened():
        return False
    rng = np.random.default_rng(2)
    for _ in range(frames):
        writer.write(rng.integers(0, 255, (size[1], size[0], 3), dtype=np.uint8))
    writer.release()
    return path.exists() and path.stat().st_size > 0


def make_pdf_bytes(pages: int = 3, password: str | None = None) -> bytes:
    doc = fitz.open()
    for i in range(pages):
        page = doc.new_page()
        page.insert_text((72, 72), f"TruthLens test page {i + 1}", fontsize=24)
    if password:
        return doc.tobytes(encryption=fitz.PDF_ENCRYPT_AES_256, user_pw=password, owner_pw=password)
    return doc.tobytes()


@pytest.fixture
def png_bytes() -> bytes:
    return make_image_bytes("PNG")


@pytest.fixture
def mp4_bytes(tmp_path: Path) -> bytes:
    p = tmp_path / "v.mp4"
    assert make_video(p), "OpenCV could not write an MP4 in this environment"
    return p.read_bytes()


@pytest.fixture
def pdf_bytes() -> bytes:
    return make_pdf_bytes(3)
