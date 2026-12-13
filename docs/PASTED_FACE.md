# Pasted-face check (face/neck seam analysis), built 2026-12-12

Requested by the project guide: when one person's face is pasted onto another person's head, the system should notice the paste, highlight the
neck/jaw in the heat map and give an appropriate result. (Status before this work and the plan: `docs/PASTED_FACE_PLAN.md`.)

## What was built

| Part | Where |
|---|---|
| Seam analysis: measures skin colour, brightness, sharpness, noise and the colour/texture step across the lower face outline between the face and the neck; draws a mismatch map over a head-and-neck crop | `ai-service/app/forensics/seam.py` |
| Fitted logistic regression (8 features) and its threshold | `ai-service/app/forensics/seam_model.json` |
| File-level decision and verdict rule | `ai-service/app/forensics/paste.py` |
| Test set, fitting and evaluation | `ai-service/training/paste_eval.py` (data in `datasets/pasted/`, not committed) |
| AI service, backend (migration V7, new fields, new image kind `seam`), PDF/JSON report section, extension ("Possible pasted face" box and a "Neck/jaw" view) | `app/inference/pipeline.py`, `backend-java/...`, `extension/src/...` |

How it behaves: for every scored face the neck must be visible and skin-coloured. If the neck/jaw skin does not match the face, the item is flagged.
For a video several frames must agree. A flagged paste **never leaves the verdict at "No manipulation detected"**: REAL-like becomes Inconclusive and
Inconclusive becomes Manipulated-like (the result says the verdict was raised and why). The Truth Score itself is not changed. The mismatch map is
labelled as a measurement of skin differences, not a neural-network explanation. `AI_SEAM_ANALYSIS=0` switches the check off.

## Measured results (test split: people the model and the seam model never saw)

Pasted test images are made by `training/paste_eval.py` by pasting the face of one person onto another person (216 real test frames from Celeb-DF v2 and
RTFS-10K "real" videos; fitting used train, the threshold used val). Tiers: hard edge, feathered edge, colour matched, Poisson blended (never used for
fitting), and "varied" (a second, independent paste generator with random shape, scale, rotation and JPEG). Neck visible in about 78-82% of frames.

| Image type | Seam check alone: flagged | Final verdict "not real-like" (old: deep model only) | Final verdict "manipulated-like" (old) |
|---|---|---|---|
| Real frames (should be low) | 4% | 17% (14%) | 7% (7%) |
| Real, re-compressed | 5% | - | - |
| Hard-edge paste | 97% | **92%** (56%) | 53% (47%) |
| Feathered paste | 72% | **80%** (53%) | 46% (38%) |
| Colour-matched paste | 52% | **69%** (47%) | 40% (31%) |
| Poisson-blended paste (unseen tier) | 13% | 48% (40%) | 25% (24%) |
| Varied paste (independent generator) | 57% | **73%** (55%) | 47% (41%) |
| AI face swaps (RTFS, not pastes) | 4% | 87% (87%) | 81% (80%) |

"Not real-like" = manipulated-like or inconclusive. The check adds about 3 points of false alarms on real frames.

Where the heat map points (150 pasted test images the seam check flagged): 92% of the mismatch map's energy lies in the neck/jaw zone and its peak is
in that zone for 100% of images; for the existing Grad-CAM the figures are 36% and 43%. (Grad-CAM sees only the face crop, which contains little neck.)

## Honest limits

* The pastes are synthetic (made by our script) on celebrity and YouTube footage; real Photoshop-style pastes may behave differently. The check was fitted on
  the same generator family, which is why the independent "varied" tier is reported separately (57% flagged).
* Careful pastes (matching skin tone and lighting, Poisson blending) are mostly missed.
* The neck must be visible and skin-coloured; collars, scarves, long hair, tight crops and profile views are reported as "could not be assessed".
* Real photos with makeup, strong lighting or tan lines can be flagged (about 4% of real test frames).
* Geometry comes from the Haar face box, not facial landmarks.
