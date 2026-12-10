from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

from app.config import Settings
from app.errors import corrupted_media, limit_exceeded


def load_image(path: Path, settings: Settings) -> Image.Image:
    """Decode an image safely: dimension check before decoding (decompression-bomb guard)."""
    try:
        with Image.open(path) as probe:
            width, height = probe.size
            if width * height > settings.max_image_pixels:
                raise limit_exceeded(
                    f"The image resolution is too high. The limit is {settings.max_image_pixels // 1_000_000} megapixels."
                )
        with Image.open(path) as img:
            img = ImageOps.exif_transpose(img)  # honour camera orientation
            img.load()  # force full decode so truncated files fail here
            return img.convert("RGB")
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError, Image.DecompressionBombError) as exc:
        raise corrupted_media("The image is corrupted or cannot be decoded.") from exc
