"""Orchestrates decode -> preprocess -> model -> aggregate for images, videos and PDFs."""

from __future__ import annotations

import time
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Optional

import numpy as np
from PIL import Image

from app.config import Settings
from app.explainability.render import overlay, png_base64
from app.forensics import paste as paste_logic
from app.forensics.seam import SeamResult, analyse_seam
from app.media.faces import FaceDetector, crop_from_box, get_detector, largest_face, preprocessing_version
from app.media.image import load_image
from app.media.pdf import render_pdf
from app.media.preprocess import PREPROCESSING_VERSION, preprocess_image
from app.media.video import sample_video
from app.models.base import DeepfakeModel
from app.schemas import Aggregate, Coverage, ExplanationImages, InferenceResponse, ItemResult, SeamItem

AGGREGATION_STRATEGY = (
    "mean calibrated manipulation probability across SCORED items (truth score = 100 x (1 - mean p)); "
    "maxRiskSequenceNumber marks the lowest-score item"
)

MOCK_NOTICE = (
    "MOCK RESULT: placeholder values produced to test service communication. "
    "No trained model was used. This is not a real authenticity assessment."
)
MODEL_NOTICE = (
    "Automated assessment of detected faces. Scores are indicative, can be wrong, and are not forensic or "
    "legal proof. Content without a detectable face cannot be scored."
)
EXPLANATION_NOTICE = (
    "Heat maps are model explanations, not proof of manipulation. Grad-CAM (EfficientNet-B0 branch) highlights "
    "regions that raised the manipulated-like score. Attention rollout (ViT-B/16 branch) shows where the "
    "transformer looked, which does not necessarily mean those regions drove the verdict. The two methods "
    "differ and may disagree."
)
SEAM_EXPLANATION_NOTICE = (
    " The neck/jaw map marks where the seam of a pasted face is suspected, from a measurement of skin colour, texture and edge "
    "differences between face and neck and, when installed, a detector trained on synthetic pastes. Warmer colours mark the "
    "suspected seam. It is an indicator, not proof."
)
NO_FACE_NOTE = "No face detected, so this item cannot be scored by the face-based model."


@dataclass
class Decoded:
    images: list[Image.Image]
    timestamps: list[Optional[float]]
    pages: list[Optional[int]]
    coverage: Coverage


@lru_cache(maxsize=2)
def _detector(path: str) -> FaceDetector:
    return get_detector(path or None)


def _decode(path: Path, media_type: str, settings: Settings, deadline: float) -> Decoded:
    if media_type == "IMAGE":
        return Decoded([load_image(path, settings)], [None], [None],
                       Coverage(unit="image", analysed=1, total=1, sampling="single image, full frame"))
    if media_type == "VIDEO":
        s = sample_video(path, settings, deadline)
        return Decoded([f.image for f in s.frames], [f.timestamp_seconds for f in s.frames],
                       [None] * len(s.frames),
                       Coverage(unit="frames", analysed=len(s.frames), total=s.total_frames,
                                durationSeconds=s.duration_seconds,
                                sampling=f"uniform temporal sampling, at most {settings.video_sample_frames} frames"))
    if media_type == "PDF":
        p = render_pdf(path, settings, deadline)
        return Decoded([pg.image for pg in p.pages], [None] * len(p.pages), [pg.page_number for pg in p.pages],
                       Coverage(unit="pages", analysed=len(p.pages), total=p.total_pages,
                                sampling=(f"pages rendered at {settings.pdf_render_dpi} DPI, evenly spaced, "
                                          f"at most {settings.max_pdf_pages_analysed} pages")))
    raise ValueError(f"Unsupported media type {media_type}")  # callers validate the type first


def analyse(path: Path, media_type: str, model: DeepfakeModel, settings: Settings) -> InferenceResponse:
    started = time.monotonic()
    decoded = _decode(path, media_type, settings, started + settings.request_timeout_seconds)
    if model.info.inference_mode == "MOCK":
        response = _analyse_mock(decoded, media_type, model)
    else:
        response = _analyse_model(decoded, media_type, model, settings)
    response.processingMs = int((time.monotonic() - started) * 1000)
    return response


# ---- MOCK: placeholder values, never a detection ---------------------------------------------

def _analyse_mock(d: Decoded, media_type: str, model: DeepfakeModel) -> InferenceResponse:
    crop = media_type != "PDF"
    arrays = [preprocess_image(img, center_crop=crop) for img in d.images]
    probabilities = model.predict(np.stack(arrays))
    items = [
        ItemResult(sequenceNumber=i, timestampSeconds=d.timestamps[i], pageNumber=d.pages[i],
                   truthScore=round(100.0 * (1.0 - p), 2), confidence=0.0, predictedClass="INCONCLUSIVE")
        for i, p in enumerate(probabilities)
    ]
    worst = min(items, key=lambda it: it.truthScore)  # type: ignore[type-var,arg-type]
    d.coverage.scored = len(items)
    return InferenceResponse(
        inferenceMode="MOCK", modelVersion=model.info.model_version,
        preprocessingVersion=PREPROCESSING_VERSION, mediaType=media_type,  # type: ignore[arg-type]
        aggregate=Aggregate(
            truthScore=round(float(np.mean([it.truthScore for it in items])), 2),
            confidence=0.0, predictedClass="INCONCLUSIVE", riskBand=None,
            strategy=AGGREGATION_STRATEGY, maxRiskSequenceNumber=worst.sequenceNumber),
        items=items, coverage=d.coverage, notice=MOCK_NOTICE, processingMs=0)


# ---- MODEL: trained hybrid, face crops, calibrated -------------------------------------------

def _analyse_model(d: Decoded, media_type: str, model: DeepfakeModel, settings: Settings) -> InferenceResponse:
    calibration = model.calibration  # type: ignore[attr-defined]
    detector = _detector(settings.face_model_path)

    boxes = [largest_face(img, detector) for img in d.images]
    crops = [None if b is None else crop_from_box(img, b) for img, b in zip(d.images, boxes)]
    scored_idx = [i for i, c in enumerate(crops) if c is not None]
    probs: dict[int, float] = {}
    if scored_idx:
        batch = np.stack([preprocess_image(crops[i], center_crop=False) for i in scored_idx])  # type: ignore[arg-type]
        probs = dict(zip(scored_idx, model.predict(batch)))

    items: list[ItemResult] = []
    for i in range(len(d.images)):
        if i in probs:
            p = probs[i]
            items.append(ItemResult(sequenceNumber=i, timestampSeconds=d.timestamps[i], pageNumber=d.pages[i],
                                    truthScore=round(100.0 * (1.0 - p), 2), confidence=round(max(p, 1 - p), 4),
                                    predictedClass=calibration.classify(p)))
        else:
            items.append(ItemResult(sequenceNumber=i, timestampSeconds=d.timestamps[i], pageNumber=d.pages[i],
                                    truthScore=None, confidence=0.0, predictedClass="INCONCLUSIVE",
                                    note=NO_FACE_NOTE))
    d.coverage.scored = len(scored_idx)
    explained = _explain(model, crops, probs, settings, items)
    seam_results = _seam(d.images, boxes, scored_idx, items, settings, model) if settings.seam_analysis else None

    if probs:
        mean_p = float(np.mean(list(probs.values())))
        scored_items = [items[i] for i in scored_idx]
        worst = min(scored_items, key=lambda it: it.truthScore)  # type: ignore[type-var,arg-type]
        aggregate = Aggregate(
            truthScore=round(100.0 * (1.0 - mean_p), 2),
            confidence=round(max(mean_p, 1 - mean_p), 4),
            predictedClass=calibration.classify(mean_p), riskBand=calibration.risk_band(mean_p),
            strategy=AGGREGATION_STRATEGY, maxRiskSequenceNumber=worst.sequenceNumber)
    else:  # nothing usable: never force a label (PRD 7.3)
        aggregate = Aggregate(truthScore=None, confidence=0.0, predictedClass="INCONCLUSIVE", riskBand=None,
                              strategy=AGGREGATION_STRATEGY, maxRiskSequenceNumber=None)

    if seam_results is not None and probs:
        finding = paste_logic.summarise([seam_results.get(i) for i in scored_idx])
        aggregate.predictedClass, aggregate.riskBand, finding.raisedVerdict = paste_logic.raise_verdict(
            aggregate.predictedClass, aggregate.riskBand, finding)
        aggregate.paste = finding

    seam_maps = any(it.explanation and it.explanation.seamImage for it in items)
    notice = (EXPLANATION_NOTICE if explained else "") + (SEAM_EXPLANATION_NOTICE if seam_maps else "")
    return InferenceResponse(
        inferenceMode="MODEL", modelVersion=model.info.model_version,
        preprocessingVersion=preprocessing_version(detector), mediaType=media_type,  # type: ignore[arg-type]
        aggregate=aggregate, items=items, coverage=d.coverage, notice=MODEL_NOTICE,
        explanationNotice=notice.strip() or None, processingMs=0)


def _learned(images, boxes, scored_idx, model):
    """PasteNet scores and maps for the scored items: ({index: (score, map)}, detector), or ({}, None) when it is not installed."""
    import torch
    from app.forensics.paste_net import crop_box, crop_to, load_detector

    detector = load_detector(getattr(model, "device", torch.device("cpu")))
    if detector is None or not scored_idx:
        return {}, None
    crops = []
    for i in scored_idx:
        arr = np.asarray(images[i].convert("RGB"))
        b = boxes[i]
        left, top, side = crop_box((int(b.x), int(b.y), int(b.w), int(b.h)), arr.shape)
        crops.append(crop_to(arr, left, top, side))
    scores, maps = detector.predict(crops)
    return {i: (float(scores[k]), maps[k], crops[k]) for k, i in enumerate(scored_idx)}, detector


def _seam(images, boxes, scored_idx, items: list[ItemResult], settings: Settings, model) -> dict:
    """Pasted-face analysis of every scored item: the rule-based face/neck seam analysis plus the learned detector (PasteNet) when installed.
    An item is flagged when either finds a paste. Maps go to the most suspicious flagged items: the learned map where the learned detector
    flagged the item, otherwise the face/neck mismatch map."""
    rules = {i: analyse_seam(images[i], boxes[i], with_map=False) for i in scored_idx}
    learned, detector = _learned(images, boxes, scored_idx, model)
    combined: dict[int, SeamResult] = {}
    for i in scored_idx:
        r, l = rules[i], learned.get(i)
        learned_flag = l is not None and l[0] >= detector.threshold
        scores = [x for x in (r.score, None if l is None else l[0]) if x is not None]
        assessable = r.assessable or l is not None
        strong = l is not None and l[0] >= detector.strong_threshold
        combined[i] = SeamResult(assessable=assessable, reason=None if assessable else r.reason, score=max(scores) if scores else None,
                                 flagged=bool(r.flagged or learned_flag), strong=bool(strong))
        items[i].seam = SeamItem(assessable=assessable, flagged=combined[i].flagged, reason=combined[i].reason,
                                 score=None if not scores else round(max(scores), 4), learnedScore=None if l is None else round(l[0], 4))
    limit = max(settings.max_explained_items, 1)
    ranked = sorted((i for i in scored_idx if combined[i].flagged), key=lambda i: combined[i].score or 0.0, reverse=True)[:limit]
    for i in ranked:
        l = learned.get(i)
        if l is not None and l[0] >= detector.threshold:
            image = png_base64(overlay(Image.fromarray(l[2]), l[1]))
        else:
            full = analyse_seam(images[i], boxes[i], with_map=True)
            image = png_base64(overlay(full.crop, full.heat))
        ex = items[i].explanation
        if ex is None:
            ex = items[i].explanation = ExplanationImages(faceImage=png_base64(crop_from_box(images[i], boxes[i])), gradcam=None, attention=None)
        ex.seamImage = image
    return combined


def _explain(model, crops, probs: dict[int, float], settings: Settings, items: list[ItemResult]) -> bool:
    """Attach heat maps to the most suspicious scored items (highest p(manipulated)). Returns True if any."""
    limit = settings.max_explained_items
    if limit <= 0 or not probs or not hasattr(model, "explain"):
        return False
    chosen = sorted(probs, key=lambda i: probs[i], reverse=True)[:limit]
    batch = np.stack([preprocess_image(crops[i], center_crop=False) for i in chosen])
    cams, atts = model.explain(batch)
    for k, i in enumerate(chosen):
        face = crops[i]
        items[i].explanation = ExplanationImages(
            faceImage=png_base64(face),
            gradcam=png_base64(overlay(face, cams[k])),
            attention=png_base64(overlay(face, atts[k])),
        )
    return True
