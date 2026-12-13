"""Face/neck seam analysis: looks for the signs of a face that was pasted onto another person's head.

A pasted face rarely matches the neck it sits on: skin colour, brightness, sharpness and noise differ, and the jawline can show a hard edge.
This module measures those differences between the face skin and the neck skin, and draws a **mismatch map** over a head-and-neck crop whose
hot spots are the neck/jaw areas that do not match the face. It is rule-based measurement plus a small logistic regression
(``seam_model.json``, fitted by ``training/paste_eval.py``), not a neural network.

Limits (also shown to users): the neck must be visible and skin-coloured, a careful paste with matching tone and lighting can pass,
and real photos with makeup, harsh light or a tan line can look like a paste. Geometry comes from the face box only (no landmarks).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import cv2
import numpy as np
from PIL import Image

from app.media.faces import FaceBox

MODEL_PATH = Path(__file__).with_name("seam_model.json")
CROP_SIZE = 224
FEATURES = ["chroma_diff", "lightness_diff", "sharpness_logratio", "noise_logratio", "jaw_edge_ratio",
            "jaw_step_chroma", "jaw_step_lightness", "jaw_step_texture"]

# Map scaling: colour differences below the first value are treated as natural, the second value is shown as fully hot.
MAP_COLOUR_LOW, MAP_COLOUR_HIGH = 8.0, 20.0
MAP_EDGE_LOW, MAP_EDGE_HIGH = 1.6, 3.6


@dataclass
class SeamResult:
    assessable: bool
    reason: Optional[str] = None  # why the neck could not be assessed
    score: Optional[float] = None  # 0-1 paste score
    flagged: bool = False
    strong: bool = False  # the learned paste detector is very confident (verdict becomes manipulated-like)
    features: dict = field(default_factory=dict)
    crop: Optional[Image.Image] = None  # head-and-neck crop (224x224)
    heat: Optional[np.ndarray] = None  # mismatch map for that crop, values 0-1
    crop_box: Optional[tuple] = None  # (left, top, side) in original pixels


def _lab(rgb: np.ndarray) -> np.ndarray:
    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB).astype(np.float32)
    lab[..., 0] *= 100.0 / 255.0
    lab[..., 1:] -= 128.0
    return lab


def skin_mask(rgb: np.ndarray) -> np.ndarray:
    ycc = cv2.cvtColor(rgb, cv2.COLOR_RGB2YCrCb)
    cr, cb, y = ycc[..., 1], ycc[..., 2], ycc[..., 0]
    return ((cr >= 133) & (cr <= 178) & (cb >= 77) & (cb <= 130) & (y >= 40) & (y <= 245)).astype(np.uint8)


def _rect(box: FaceBox, fx0: float, fx1: float, fy0: float, fy1: float, shape) -> tuple[int, int, int, int]:
    h, w = shape[:2]
    x0, x1 = box.x + fx0 * box.w, box.x + fx1 * box.w
    y0, y1 = box.y + fy0 * box.h, box.y + fy1 * box.h
    return int(max(x0, 0)), int(max(y0, 0)), int(min(x1, w)), int(min(y1, h))


def _inside_fraction(box: FaceBox, fx0, fx1, fy0, fy1, shape) -> float:
    h, w = shape[:2]
    full = (fx1 - fx0) * box.w * (fy1 - fy0) * box.h
    x0, x1 = max(box.x + fx0 * box.w, 0), min(box.x + fx1 * box.w, w)
    y0, y1 = max(box.y + fy0 * box.h, 0), min(box.y + fy1 * box.h, h)
    return max(x1 - x0, 0) * max(y1 - y0, 0) / full if full > 0 else 0.0


FACE_RECTS = [(0.12, 0.34, 0.50, 0.72), (0.66, 0.88, 0.50, 0.72), (0.30, 0.70, 0.08, 0.22)]  # cheeks and forehead
NECK_RECT = (0.22, 0.78, 1.08, 1.42)  # below the chin


def _pixels(arr: np.ndarray, rects) -> np.ndarray:
    return np.concatenate([arr[y0:y1, x0:x1].reshape(-1, *arr.shape[2:]) for x0, y0, x1, y1 in rects if x1 > x0 and y1 > y0])


def _jaw_band(box: FaceBox, shape, thickness: float) -> np.ndarray:
    """Thin band along the lower face outline (the place where a pasted face would end)."""
    m = np.zeros(shape[:2], np.uint8)
    cx, cy = box.x + box.w / 2, box.y + box.h * 0.5
    pts = [(cx + 0.5 * box.w * np.cos(t), cy + 0.5 * box.h * np.sin(t)) for t in np.radians(np.arange(20, 161, 4))]
    cv2.polylines(m, [np.array(pts, np.int32)], False, 1, max(3, int(thickness * box.h)))
    return m


def _arc_ring(box: FaceBox, shape, r0: float, r1: float) -> np.ndarray:
    """Ring segment along the lower face outline between the radii r0 and r1 (fractions of the face ellipse)."""
    cx, cy = box.x + box.w / 2, box.y + box.h * 0.5
    ang = np.radians(np.arange(20, 161, 4))
    outer = [(cx + r1 * 0.5 * box.w * np.cos(t), cy + r1 * 0.5 * box.h * np.sin(t)) for t in ang]
    inner = [(cx + r0 * 0.5 * box.w * np.cos(t), cy + r0 * 0.5 * box.h * np.sin(t)) for t in ang[::-1]]
    m = np.zeros(shape[:2], np.uint8)
    cv2.fillPoly(m, [np.array(outer + inner, np.int32)], 1)
    return m.astype(bool)


def _jaw_steps(lab, lap, skin, box: FaceBox) -> tuple[float, float, float]:
    """Largest skin-colour / lightness / texture jump across the lower face outline, searched over several radii.
    A natural face fades into its neck; a pasted face often ends in a step."""
    best = [0.0, 0.0, 0.0]
    for s in (0.88, 0.94, 1.0, 1.06, 1.12):
        inside, outside = _arc_ring(box, skin.shape, s - 0.06, s - 0.01) & (skin > 0), _arc_ring(box, skin.shape, s + 0.01, s + 0.06) & (skin > 0)
        if inside.sum() < 80 or outside.sum() < 80:
            continue
        mi, mo = np.median(lab[inside], axis=0), np.median(lab[outside], axis=0)
        best[0] = max(best[0], float(np.hypot(*(mi[1:] - mo[1:]))))
        best[1] = max(best[1], float(abs(mi[0] - mo[0])))
        best[2] = max(best[2], float(abs(np.log((lap[inside].var() + 1) / (lap[outside].var() + 1)))))
    return best[0], best[1], best[2]


def extract(rgb: np.ndarray, box: FaceBox) -> tuple[Optional[dict], Optional[str], dict]:
    """Seam features for one face. Returns (features or None, reason when None, internals for the map)."""
    shape = rgb.shape
    if min(box.w, box.h) < 60:
        return None, "face too small to compare with the neck", {}
    if _inside_fraction(box, *NECK_RECT, shape) < 0.7:
        return None, "the neck is outside the picture", {}
    lab, gray, skin = _lab(rgb), cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype(np.float32), skin_mask(rgb)

    f_rects = [_rect(box, *r, shape) for r in FACE_RECTS]
    n_rect = _rect(box, *NECK_RECT, shape)
    f_skin, n_skin = _pixels(skin, f_rects).astype(bool), _pixels(skin, [n_rect]).astype(bool)
    if f_skin.sum() < 200:
        return None, "not enough visible face skin", {}
    if n_skin.sum() < 250 or n_skin.mean() < 0.3:
        return None, "the neck is covered (collar, scarf, hair) or not skin-coloured", {}
    f_lab, n_lab = _pixels(lab, f_rects)[f_skin], _pixels(lab, [n_rect])[n_skin]
    f_med, n_med = np.median(f_lab, axis=0), np.median(n_lab, axis=0)

    lap = cv2.Laplacian(gray, cv2.CV_32F)
    f_lap, n_lap = _pixels(lap, f_rects), _pixels(lap, [n_rect])
    mad = lambda v: float(np.median(np.abs(v - np.median(v))) + 1e-3)  # noqa: E731
    sobel = cv2.magnitude(cv2.Sobel(cv2.GaussianBlur(gray, (0, 0), 1.0), cv2.CV_32F, 1, 0), cv2.Sobel(cv2.GaussianBlur(gray, (0, 0), 1.0), cv2.CV_32F, 0, 1))
    band = _jaw_band(box, shape, 0.07).astype(bool)
    jaw_edge = float(sobel[band].mean()) / (float(_pixels(sobel, f_rects).mean()) + 1e-3) if band.any() else 1.0

    feats = {
        "chroma_diff": float(np.hypot(*(f_med[1:] - n_med[1:]))),
        "lightness_diff": float(abs(f_med[0] - n_med[0])),
        "sharpness_logratio": float(abs(np.log((f_lap.var() + 1) / (n_lap.var() + 1)))),
        "noise_logratio": float(abs(np.log(mad(f_lap) / mad(n_lap)))),
        "jaw_edge_ratio": jaw_edge,
    }
    feats["jaw_step_chroma"], feats["jaw_step_lightness"], feats["jaw_step_texture"] = _jaw_steps(lab, lap, skin, box)
    return feats, None, {"lab": lab, "f_med": f_med}


def head_neck_crop(img: Image.Image, box: FaceBox) -> tuple[Image.Image, tuple]:
    w, h = img.size
    side = min(2.1 * max(box.w, box.h), float(min(w, h)))
    cx, cy = box.x + box.w / 2, box.y + box.h * 0.8
    left, top = min(max(cx - side / 2, 0.0), w - side), min(max(cy - side / 2, 0.0), h - side)
    crop = img.convert("RGB").crop((round(left), round(top), round(left + side), round(top + side)))
    return crop.resize((CROP_SIZE, CROP_SIZE), Image.Resampling.BICUBIC), (left, top, side)


def mismatch_map(crop: Image.Image, box: FaceBox, crop_box: tuple, f_med: np.ndarray) -> np.ndarray:
    """Heat map (224x224, 0-1) of the neck/jaw areas whose skin does not match the face."""
    left, top, side = crop_box
    k = CROP_SIZE / side
    rgb = np.asarray(crop)
    lab, skin = _lab(rgb), skin_mask(rgb).astype(np.float32)
    d = np.hypot(lab[..., 1] - f_med[1], lab[..., 2] - f_med[2]) + 0.5 * np.abs(lab[..., 0] - f_med[0])
    m_colour = np.clip((d - MAP_COLOUR_LOW) / (MAP_COLOUR_HIGH - MAP_COLOUR_LOW), 0, 1) * cv2.GaussianBlur(skin, (0, 0), 2)

    zone = np.zeros((CROP_SIZE, CROP_SIZE), np.float32)
    x0, x1 = (box.x + 0.0 * box.w - left) * k, (box.x + 1.0 * box.w - left) * k
    y0, y1 = (box.y + 0.85 * box.h - top) * k, (box.y + 1.75 * box.h - top) * k
    zone[max(int(y0), 0):max(int(y1), 0), max(int(x0 - 0.1 * box.w * k), 0):max(int(x1 + 0.1 * box.w * k), 0)] = 1.0
    zone = cv2.GaussianBlur(zone, (0, 0), 6)

    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype(np.float32)
    g = cv2.GaussianBlur(gray, (0, 0), 1.0)
    sob = cv2.magnitude(cv2.Sobel(g, cv2.CV_32F, 1, 0), cv2.Sobel(g, cv2.CV_32F, 0, 1))
    shifted = FaceBox((box.x - left) * k, (box.y - top) * k, box.w * k, box.h * k, 1.0)
    ref = float(_pixels(sob, [_rect(shifted, *r, sob.shape) for r in FACE_RECTS]).mean()) + 1e-3
    band = cv2.GaussianBlur(_jaw_band(shifted, sob.shape, 0.10).astype(np.float32), (0, 0), 4)
    m_edge = np.clip((sob / ref - MAP_EDGE_LOW) / (MAP_EDGE_HIGH - MAP_EDGE_LOW), 0, 1) * np.clip(band * 3, 0, 1)

    heat = np.maximum(m_colour * zone, 0.8 * cv2.GaussianBlur(m_edge, (0, 0), 3))
    return np.clip(cv2.GaussianBlur(heat, (0, 0), 4) * 1.4, 0, 1)


_model_cache: dict = {}


def load_model(path: Path = MODEL_PATH) -> Optional[dict]:
    if path not in _model_cache:
        _model_cache[path] = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None
    return _model_cache[path]


def paste_probability(feats: dict, model: dict) -> float:
    z = model["intercept"] + sum(model["coef"][n] * (feats[n] - model["mean"][n]) / model["std"][n] for n in FEATURES)
    return float(1.0 / (1.0 + np.exp(-np.clip(z, -30, 30))))


def analyse_seam(img: Image.Image, box: FaceBox, with_map: bool = True, model: Optional[dict] = None) -> SeamResult:
    rgb = np.asarray(img.convert("RGB"))
    feats, reason, inner = extract(rgb, box)
    if feats is None:
        return SeamResult(assessable=False, reason=reason)
    model = model if model is not None else load_model()
    score = paste_probability(feats, model) if model else None
    result = SeamResult(assessable=True, score=score, flagged=bool(model and score >= model["threshold"]), features=feats)
    if with_map:
        crop, crop_box = head_neck_crop(img, box)
        result.crop, result.crop_box = crop, crop_box
        result.heat = mismatch_map(crop, box, crop_box, inner["f_med"])
    return result
