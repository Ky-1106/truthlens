"""Bounded PDF page rendering (PRD 7.4). Analyses rendered visual content only; does not verify
signatures or document provenance."""

from __future__ import annotations

import math
import time
from dataclasses import dataclass
from pathlib import Path

import pymupdf as fitz  # PyMuPDF
import numpy as np
from PIL import Image

from app.config import Settings
from app.errors import analysis_timeout, corrupted_media, limit_exceeded

_MAX_PAGES = 5000


@dataclass(frozen=True)
class RenderedPage:
    page_number: int  # 1-based
    image: Image.Image


@dataclass(frozen=True)
class PdfSample:
    pages: list[RenderedPage]
    total_pages: int


def render_pdf(path: Path, settings: Settings, deadline: float) -> PdfSample:
    try:
        # Open from memory so no file handle can outlive a failed open (newer PyMuPDF keeps one,
        # which blocks temp-file deletion on Windows). Upload size is already capped upstream.
        doc = fitz.open(stream=path.read_bytes(), filetype="pdf")
    except Exception as exc:  # PyMuPDF raises several error types for malformed files
        raise corrupted_media("The PDF is corrupted or cannot be opened.") from exc

    try:
        if doc.needs_pass or doc.is_encrypted:
            raise corrupted_media("Password-protected PDFs are not supported.")
        total = doc.page_count
        if total <= 0:
            raise corrupted_media("The PDF contains no pages.")
        if total > _MAX_PAGES:
            raise limit_exceeded("The PDF has too many pages.")

        count = min(settings.max_pdf_pages_analysed, total)
        indices = sorted({int(i) for i in np.linspace(0, total - 1, count)})

        pages: list[RenderedPage] = []
        for i in indices:
            if time.monotonic() > deadline:
                raise analysis_timeout()
            try:
                page = doc.load_page(i)
                # Clamp DPI so a huge page can't exhaust memory.
                rect = page.rect
                dpi = float(settings.pdf_render_dpi)
                pixels = (rect.width / 72 * dpi) * (rect.height / 72 * dpi)
                if pixels > settings.max_render_pixels:
                    dpi *= math.sqrt(settings.max_render_pixels / pixels)
                pix = page.get_pixmap(matrix=fitz.Matrix(dpi / 72, dpi / 72), alpha=False)
                img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            except Exception as exc:
                raise corrupted_media(f"Page {i + 1} of the PDF could not be rendered.") from exc
            pages.append(RenderedPage(i + 1, img))
        return PdfSample(pages, total)
    finally:
        doc.close()
