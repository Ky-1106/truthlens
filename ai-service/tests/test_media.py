from __future__ import annotations

import dataclasses
import time
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from app.errors import ServiceError
from app.media.image import load_image
from app.media.pdf import render_pdf
from app.media.preprocess import INPUT_SIZE, preprocess_image
from app.media.sniff import detect_media_type
from app.media.video import sample_video
from tests.conftest import make_image_bytes, make_pdf_bytes, make_video


def _write(tmp_path: Path, name: str, data: bytes) -> Path:
    p = tmp_path / name
    p.write_bytes(data)
    return p


def _deadline() -> float:
    return time.monotonic() + 60


def _code(excinfo) -> str:
    return excinfo.value.code


# ---- sniffing --------------------------------------------------------------------------------

@pytest.mark.parametrize("fmt", ["PNG", "JPEG", "WEBP"])
def test_sniff_images(tmp_path, fmt):
    assert detect_media_type(_write(tmp_path, "a", make_image_bytes(fmt))) == "IMAGE"


def test_sniff_pdf_and_video(tmp_path, mp4_bytes):
    assert detect_media_type(_write(tmp_path, "a", make_pdf_bytes(1))) == "PDF"
    assert detect_media_type(_write(tmp_path, "b", mp4_bytes)) == "VIDEO"


def test_sniff_rejects_gif_and_executables(tmp_path):
    for data in (b"GIF89a" + b"\0" * 50, b"MZ" + b"\0" * 50, b""):
        with pytest.raises(ServiceError) as e:
            detect_media_type(_write(tmp_path, "x", data))
        assert _code(e) == "UNSUPPORTED_MEDIA_TYPE"


# ---- images ----------------------------------------------------------------------------------

def test_load_and_preprocess_image(tmp_path, settings):
    img = load_image(_write(tmp_path, "a.png", make_image_bytes("PNG", (400, 200))), settings)
    arr = preprocess_image(img)
    assert arr.shape == (3, INPUT_SIZE, INPUT_SIZE)
    assert arr.dtype == np.float32
    assert -3.0 < float(arr.min()) and float(arr.max()) < 3.0  # ImageNet-normalised range


def test_preprocess_handles_non_rgb_and_tiny_images():
    for mode in ("L", "RGBA", "P"):
        arr = preprocess_image(Image.new(mode, (10, 7)))
        assert arr.shape == (3, INPUT_SIZE, INPUT_SIZE)


def test_truncated_image_is_corrupted(tmp_path, settings):
    data = make_image_bytes("PNG")
    with pytest.raises(ServiceError) as e:
        load_image(_write(tmp_path, "a.png", data[: len(data) // 2]), settings)
    assert _code(e) == "CORRUPTED_MEDIA"


def test_image_over_pixel_limit_is_rejected_before_decoding(tmp_path, settings):
    small = dataclasses.replace(settings, max_image_pixels=1000)
    with pytest.raises(ServiceError) as e:
        load_image(_write(tmp_path, "a.png", make_image_bytes("PNG", (100, 100))), small)
    assert _code(e) == "LIMIT_EXCEEDED"


# ---- video -----------------------------------------------------------------------------------

def test_video_sampling_is_bounded_and_timestamped(tmp_path, settings):
    path = tmp_path / "v.mp4"
    assert make_video(path, frames=60, fps=10)  # 6 s, 60 frames
    s = dataclasses.replace(settings, video_sample_frames=8)
    sample = sample_video(path, s, _deadline())

    assert 1 <= len(sample.frames) <= 8
    assert sample.total_frames == 60
    ts = [f.timestamp_seconds for f in sample.frames]
    assert ts == sorted(ts) and ts[0] == 0.0
    assert ts[-1] <= 6.0
    assert all(f.image.size == (64, 48) for f in sample.frames)


def test_short_video_uses_every_frame_available(tmp_path, settings):
    path = tmp_path / "v.mp4"
    assert make_video(path, frames=5, fps=10)
    sample = sample_video(path, settings, _deadline())
    assert len(sample.frames) == 5


def test_video_longer_than_limit_is_rejected(tmp_path, settings):
    path = tmp_path / "v.mp4"
    assert make_video(path, frames=50, fps=10)  # 5 s
    with pytest.raises(ServiceError) as e:
        sample_video(path, dataclasses.replace(settings, max_video_seconds=2), _deadline())
    assert _code(e) == "LIMIT_EXCEEDED"


def test_corrupted_video_is_rejected(tmp_path, settings):
    path = _write(tmp_path, "v.mp4", b"\x00\x00\x00\x18ftypisom" + b"\x00" * 200)
    with pytest.raises(ServiceError) as e:
        sample_video(path, settings, _deadline())
    assert _code(e) == "CORRUPTED_MEDIA"


def test_video_deadline_is_enforced(tmp_path, settings):
    path = tmp_path / "v.mp4"
    assert make_video(path, frames=20)
    with pytest.raises(ServiceError) as e:
        sample_video(path, settings, time.monotonic() - 1)
    assert _code(e) == "ANALYSIS_TIMEOUT"


def test_webm_if_encoder_available(tmp_path, settings):
    path = tmp_path / "v.webm"
    if not make_video(path, frames=20, fourcc="VP80"):
        pytest.skip("this OpenCV build cannot encode WEBM")
    assert len(sample_video(path, settings, _deadline()).frames) >= 1


# ---- PDF -------------------------------------------------------------------------------------

def test_pdf_pages_are_rendered_with_numbers(tmp_path, settings):
    sample = render_pdf(_write(tmp_path, "a.pdf", make_pdf_bytes(3)), settings, _deadline())
    assert sample.total_pages == 3
    assert [p.page_number for p in sample.pages] == [1, 2, 3]
    assert all(p.image.width > 100 for p in sample.pages)


def test_pdf_page_count_is_bounded_and_evenly_spaced(tmp_path, settings):
    s = dataclasses.replace(settings, max_pdf_pages_analysed=3)
    sample = render_pdf(_write(tmp_path, "a.pdf", make_pdf_bytes(10)), s, _deadline())
    assert sample.total_pages == 10
    assert [p.page_number for p in sample.pages] == [1, 5, 10]


def test_render_dpi_is_clamped_for_huge_pages(tmp_path, settings):
    s = dataclasses.replace(settings, max_render_pixels=10_000)
    sample = render_pdf(_write(tmp_path, "a.pdf", make_pdf_bytes(1)), s, _deadline())
    assert sample.pages[0].image.width * sample.pages[0].image.height <= 12_000


def test_encrypted_pdf_is_rejected(tmp_path, settings):
    with pytest.raises(ServiceError) as e:
        render_pdf(_write(tmp_path, "a.pdf", make_pdf_bytes(1, password="secret")), settings, _deadline())
    assert _code(e) == "CORRUPTED_MEDIA"


def test_garbage_pdf_is_corrupted(tmp_path, settings):
    with pytest.raises(ServiceError) as e:
        render_pdf(_write(tmp_path, "a.pdf", b"%PDF-1.4\nthis is not a pdf"), settings, _deadline())
    assert _code(e) == "CORRUPTED_MEDIA"
