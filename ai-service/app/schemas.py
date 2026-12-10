"""Response schemas for the internal inference API (see shared/api-contracts/)."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel

MediaKind = Literal["IMAGE", "VIDEO", "PDF"]
InferenceMode = Literal["MOCK", "MODEL"]
PredictedClass = Literal["REAL_LIKE", "MANIPULATED_LIKE", "INCONCLUSIVE"]
RiskBand = Literal["LOW", "MEDIUM", "HIGH"]


class ExplanationImages(BaseModel):
    """Base64 PNGs (224x224) for one analysed face. Model explanations, not proof of manipulation."""

    faceImage: str  # the exact face crop the model saw
    gradcam: str  # Grad-CAM overlay, EfficientNet-B0 (local/CNN) branch
    attention: str  # attention-rollout overlay, ViT-B/16 (global) branch


class ItemResult(BaseModel):
    """Result for one analysed unit: the image itself, a video frame, or a PDF page."""

    sequenceNumber: int
    timestampSeconds: Optional[float] = None  # video frames
    pageNumber: Optional[int] = None  # PDF pages (1-based)
    truthScore: Optional[float] = None  # 100 * (1 - p(manipulated)); None when the item could not be scored
    confidence: float  # 0-1 calibrated certainty; 0 for MOCK or unscored items
    predictedClass: PredictedClass
    note: Optional[str] = None  # why an item was not scored, e.g. no face detected
    explanation: Optional[ExplanationImages] = None  # only for the most suspicious scored items


class Coverage(BaseModel):
    unit: Literal["image", "frames", "pages"]
    analysed: int  # items decoded and examined
    total: Optional[int] = None  # frames/pages available in the media, when known
    scored: Optional[int] = None  # items the model could actually score (a usable face was found)
    durationSeconds: Optional[float] = None  # video length, for the timeline axis
    sampling: str  # human-readable description of how items were chosen


class Aggregate(BaseModel):
    truthScore: Optional[float] = None  # None when nothing could be scored
    confidence: float
    predictedClass: PredictedClass
    riskBand: Optional[RiskBand] = None
    strategy: str  # documented aggregation strategy
    maxRiskSequenceNumber: Optional[int] = None  # scored item with the lowest truth score


class InferenceResponse(BaseModel):
    inferenceMode: InferenceMode
    modelVersion: str
    preprocessingVersion: str
    mediaType: MediaKind
    aggregate: Aggregate
    items: list[ItemResult]
    coverage: Coverage
    notice: str
    explanationNotice: Optional[str] = None  # how to read the heat maps (MODEL mode only)
    processingMs: int
