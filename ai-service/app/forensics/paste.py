"""File-level decision for the face/neck seam analysis, and how it changes the overall verdict."""

from __future__ import annotations

import math
from typing import Optional

from app.forensics.seam import SeamResult
from app.schemas import PasteFinding

FLAGGED_TEXT = ("Face and neck do not match: the skin colour, texture or edge changes where the face meets the neck or jawline. "
                "This can happen when one person's face is pasted onto another person's head. It is an indicator, not proof.")
STRONG_TEXT = ("A pasted face is very likely: the paste detector is highly confident that this face was pasted onto another head, and the seam "
               "along the jawline and neck is marked on the map. It is a strong indicator, not proof.")
CLEAR_TEXT = "No face/neck mismatch was found in the items where the neck was visible."


def summarise(results: list[Optional[SeamResult]]) -> PasteFinding:
    """``results`` has one entry per scored item (None when the seam analysis did not run)."""
    assessed = [r for r in results if r is not None and r.assessable]
    flagged = [r for r in assessed if r.flagged]
    if not assessed:
        reasons = [r.reason for r in results if r is not None and r.reason]
        why = reasons[0] if reasons else "no usable face"
        return PasteFinding(status="NOT_ASSESSABLE", message=f"The face/neck seam could not be assessed: {why}.")
    needed = 1 if len(assessed) == 1 else max(2, math.ceil(len(assessed) / 2))  # several frames must agree
    scores = [r.score for r in assessed if r.score is not None]
    flag = len(flagged) >= needed
    strong = flag and sum(1 for r in assessed if r.strong) >= needed
    return PasteFinding(status="FLAGGED" if flag else "NOT_FLAGGED", score=round(sum(scores) / len(scores), 4) if scores else None,
                        assessedItems=len(assessed), flaggedItems=len(flagged), strong=strong,
                        message=(STRONG_TEXT if strong else FLAGGED_TEXT) if flag else CLEAR_TEXT)


def raise_verdict(predicted: str, risk: Optional[str], finding: PasteFinding) -> tuple[str, Optional[str], bool]:
    """A flagged paste never leaves the verdict at 'no manipulation detected' (it lifts it one step); a strong finding (the learned detector
    is very confident) makes it manipulated-like. Returns (class, risk band, raised?)."""
    if finding.status != "FLAGGED":
        return predicted, risk, False
    if finding.strong:
        return "MANIPULATED_LIKE", "HIGH", predicted != "MANIPULATED_LIKE"
    if predicted == "REAL_LIKE":
        return "INCONCLUSIVE", "MEDIUM", True
    if predicted == "INCONCLUSIVE":
        return "MANIPULATED_LIKE", "HIGH", True
    return predicted, risk, False
