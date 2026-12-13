"""High-quality ("seamless") face-paste generator for building and testing the pasted-face detector.

Unlike the simple pastes in ``paste_eval.py`` (cut-out ellipse, optional feathering), a seamless paste is eye-aligned to the target face, colour
harmonised, Poisson (gradient-domain) blended, sharpness and noise matched, and re-compressed. It is made ONLY from the research datasets'
frames, for training and testing a detector; it is not a general face-swap tool (no identity model, no video, fixed poses only).

``seamless_paste`` also returns the exact blend mask, so the detector can be trained and scored on WHERE the seam is.
"""

from __future__ import annotations

import io
import random

import cv2
import numpy as np
from PIL import Image

_EYE = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_eye.xml")


def eye_centres(bgr: np.ndarray, box: tuple[int, int, int, int]):
    """Centres of the two eyes inside a face box (Haar eye cascade), or None."""
    x, y, w, h = box
    gray = cv2.cvtColor(bgr[y:y + int(h * 0.62), x:x + w], cv2.COLOR_BGR2GRAY)
    eyes = _EYE.detectMultiScale(gray, 1.1, 5, minSize=(max(12, w // 10),) * 2)
    if len(eyes) < 2:
        return None
    eyes = sorted(eyes, key=lambda e: -e[2] * e[3])[:2]
    pts = sorted([(x + ex + ew / 2, y + ey + eh / 2) for ex, ey, ew, eh in eyes])
    if abs(pts[0][1] - pts[1][1]) > 0.25 * w or pts[1][0] - pts[0][0] < 0.2 * w:
        return None
    return pts


def _align(donor, dbox, target_shape, tbox):
    """Warp the donor image so its face lies on the target face (eyes if both found, otherwise the boxes)."""
    dx, dy, dw, dh = dbox
    tx, ty, tw, th = tbox
    de, te = eye_centres(donor, dbox), None
    return de, te


def seamless_paste(donor: np.ndarray, dbox, target: np.ndarray, tbox, rng: random.Random, strength: float = 1.0):
    """Paste the donor's face onto the target's head. Returns (BGR image, blend mask float32 0-1 in target coordinates)."""
    th_, tw_ = target.shape[:2]
    dx, dy, dw, dh = dbox
    tx, ty, tw, th = tbox
    # 1. alignment: similarity transform from the donor face box to the target face box, refined with the eyes when both are found
    src = np.float32([[dx, dy], [dx + dw, dy], [dx, dy + dh]])
    dst = np.float32([[tx, ty], [tx + tw, ty], [tx, ty + th]])
    M = cv2.getAffineTransform(src, dst)
    de, tr = eye_centres(donor, dbox), eye_centres(target, tbox)
    if de and tr:
        a = np.float32(de)
        b = np.float32(tr)
        vec_a, vec_b = a[1] - a[0], b[1] - b[0]
        scale = np.linalg.norm(vec_b) / max(np.linalg.norm(vec_a), 1e-3)
        ang = np.arctan2(vec_b[1], vec_b[0]) - np.arctan2(vec_a[1], vec_a[0])
        c, s = scale * np.cos(ang), scale * np.sin(ang)
        R = np.float32([[c, -s], [s, c]])
        t = b.mean(0) - R @ a.mean(0)
        M = np.hstack([R, t[:, None]]).astype(np.float32)
    warped = cv2.warpAffine(donor, M, (tw_, th_), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT)

    # 2. mask: face ellipse (a little smaller than the box, as real swaps leave hairline and ears), irregular, feathered
    cx, cy = tx + tw * (0.5 + rng.uniform(-0.02, 0.02)), ty + th * (0.52 + rng.uniform(-0.03, 0.03))
    ax, ay = tw * rng.uniform(0.38, 0.46), th * rng.uniform(0.44, 0.54)
    mask = np.zeros((th_, tw_), np.float32)
    cv2.ellipse(mask, (int(cx), int(cy)), (int(ax), int(ay)), rng.uniform(-4, 4), 0, 360, 1.0, -1)
    hard = (mask > 0.5).astype(np.uint8) * 255

    # 3. colour harmonisation on skin inside the face, Lab mean/std transfer
    t_lab = cv2.cvtColor(target, cv2.COLOR_BGR2LAB).astype(np.float32)
    w_lab = cv2.cvtColor(warped, cv2.COLOR_BGR2LAB).astype(np.float32)
    inner = cv2.erode(hard, np.ones((15, 15), np.uint8)) > 0
    if inner.sum() > 500:
        mu_t, sd_t = t_lab[inner].mean(0), t_lab[inner].std(0) + 1e-3
        mu_w, sd_w = w_lab[inner].mean(0), w_lab[inner].std(0) + 1e-3
        k = rng.uniform(0.75, 1.0) * strength
        harmonised = (w_lab - mu_w) / sd_w * (sd_w + (sd_t - sd_w) * k) + (mu_w + (mu_t - mu_w) * k)
        warped = cv2.cvtColor(np.clip(harmonised, 0, 255).astype(np.uint8), cv2.COLOR_LAB2BGR)

    # 4. sharpness match: blur the donor face if it is sharper than the target face
    def lapvar(img, m):
        g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
        return float(cv2.Laplacian(g, cv2.CV_32F)[m].var()) + 1e-3

    if inner.sum() > 500:
        ratio = lapvar(warped, inner) / lapvar(target, inner)
        if ratio > 1.2:
            sigma = min(2.5, 0.5 * np.sqrt(ratio - 1))
            warped = cv2.GaussianBlur(warped, (0, 0), sigma)

    # 5. Poisson (gradient-domain) blend
    x0, y0, bw, bh = cv2.boundingRect(hard)
    centre = (x0 + bw // 2, y0 + bh // 2)
    flags = cv2.NORMAL_CLONE  # MIXED_CLONE keeps donor background texture inside the mask, which leaves visible patches
    try:
        out = cv2.seamlessClone(warped, target, hard, centre, flags)
    except cv2.error:
        soft = cv2.GaussianBlur(mask, (0, 0), 6)[..., None]
        out = (warped * soft + target * (1 - soft)).astype(np.uint8)

    # 6. add the target's own noise level inside the pasted region, then re-compress like a shared image
    noise = rng.uniform(0.0, 3.0)
    if noise > 0.3:
        grain = np.random.default_rng(rng.randrange(1 << 30)).normal(0, noise, out.shape).astype(np.float32)
        soft = cv2.GaussianBlur(mask, (0, 0), 4)[..., None]
        out = np.clip(out.astype(np.float32) + grain * soft, 0, 255).astype(np.uint8)
    buf = io.BytesIO()
    Image.fromarray(cv2.cvtColor(out, cv2.COLOR_BGR2RGB)).save(buf, "JPEG", quality=rng.randint(78, 95))
    out = cv2.cvtColor(np.asarray(Image.open(buf).convert("RGB")), cv2.COLOR_RGB2BGR)
    return out, cv2.GaussianBlur(mask, (0, 0), 2)


def pose_signature(bgr: np.ndarray, box):
    """(aspect, eye distance / face width, eye tilt) used to pick donors whose face geometry resembles the target's; None if eyes are not found."""
    eyes = eye_centres(bgr, box)
    if not eyes:
        return None
    (x1, y1), (x2, y2) = eyes
    return np.array([box[2] / box[3], (x2 - x1) / box[2], (y2 - y1) / max(x2 - x1, 1)])


def pick_donor(target_sig, candidates, rng: random.Random, tries: int = 12):
    """Among random candidate (signature, payload) pairs return the payload with the closest geometry to the target."""
    pool = [c for c in rng.sample(candidates, min(tries, len(candidates))) if c[0] is not None]
    if not pool or target_sig is None:
        return rng.choice(candidates)[1]
    return min(pool, key=lambda c: float(np.abs((c[0] - target_sig) / np.array([0.1, 0.05, 0.1])).sum()))[1]
