"""Bounded video frame sampling (PRD 7.4): uniform temporal sampling with a timestamp per frame."""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from app.config import Settings
from app.errors import analysis_timeout, corrupted_media, limit_exceeded

# Safety net when container metadata is missing: never scan more frames than this.
_MAX_SCAN_FRAMES = 60 * 600


@dataclass(frozen=True)
class SampledFrame:
    index: int
    timestamp_seconds: float
    image: Image.Image


@dataclass(frozen=True)
class VideoSample:
    frames: list[SampledFrame]
    total_frames: int
    duration_seconds: float


def _count_frames(path: Path, deadline: float) -> int:
    """Fallback for containers (e.g. WEBM) that don't report a frame count: count by grabbing."""
    cap = cv2.VideoCapture(str(path))
    try:
        n = 0
        while cap.grab():
            n += 1
            if n > _MAX_SCAN_FRAMES:
                raise limit_exceeded("The video is too long.")
            if time.monotonic() > deadline:
                raise analysis_timeout()
        return n
    finally:
        cap.release()


def sample_video(path: Path, settings: Settings, deadline: float) -> VideoSample:
    cap = cv2.VideoCapture(str(path))
    try:
        if not cap.isOpened():
            raise corrupted_media("The video could not be opened or decoded.")

        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        if width <= 0 or height <= 0:
            raise corrupted_media("The video could not be opened or decoded.")
        if width * height > settings.max_image_pixels:
            raise limit_exceeded("The video resolution is too high.")

        fps = cap.get(cv2.CAP_PROP_FPS)
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        if fps <= 0 or fps > 1000:
            fps = 0.0
        if total <= 0:
            total = _count_frames(path, deadline)
        if total <= 0:
            raise corrupted_media("The video contains no decodable frames.")

        if fps > 0:
            duration = total / fps
            if duration > settings.max_video_seconds:
                raise limit_exceeded(
                    f"The video is too long. The limit is {settings.max_video_seconds} seconds."
                )

        count = min(settings.video_sample_frames, total)
        targets = sorted({int(i) for i in np.linspace(0, total - 1, count)})
        wanted = set(targets)

        frames: list[SampledFrame] = []
        for idx in range(total):
            if time.monotonic() > deadline:
                raise analysis_timeout()
            if not cap.grab():
                break  # metadata over-reported the frame count; use what we decoded
            if idx in wanted:
                ok, bgr = cap.retrieve()
                if not ok or bgr is None:
                    continue
                ts = idx / fps if fps > 0 else cap.get(cv2.CAP_PROP_POS_MSEC) / 1000.0
                rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
                frames.append(SampledFrame(idx, round(float(ts), 3), Image.fromarray(rgb)))
                if len(frames) == len(targets):
                    break

        if not frames:
            raise corrupted_media("No frames could be decoded from the video.")
        duration = total / fps if fps > 0 else frames[-1].timestamp_seconds
        return VideoSample(frames, total, round(float(duration), 3))
    finally:
        cap.release()
