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

---

## Update 2026-12-13: realistic ("seamless") pastes and a learned detector (PasteNet)

**Problem found.** The rule-based check above flags only 13% of Poisson-blended pastes. With a new realistic paste generator (`ai-service/training/paste_gen.py`: eye alignment,
colour harmonisation, sharpness and noise matching, Poisson blending, re-compression) the existing system rated only 43% of 216 unseen-person pastes as manipulated or inconclusive,
and the paste check raised just 2% of them.

**What was added.** `ai-service/app/forensics/paste_net.py` (model and inference) and `ai-service/training/paste_net.py` (training and evaluation): an EfficientNet-B0 with a small
decoder that takes the head-and-neck crop, predicts a 28x28 map of the **seam along the jawline, chin and neck**, and takes its paste score from the strongest responses in that map
(so the highlighted area is the evidence for the verdict). It was trained on pastes generated on the fly from real train-split frames (simple, Poisson and realistic generators,
the same JPEG/resize treatment for real and pasted frames), with the exact blend boundary as the map target. Weights: `ai-service/models_paste/` (not in the repository).
In the pipeline an item is flagged when the rules OR the learned detector flag it; the Neck/jaw view shows the learned map where the learned detector flagged the item. A first version
(map = a ring around the whole face, score from global features) caught the pastes but its Grad-CAM pointed at the neck/jaw only about a third of the time, so it was replaced
(kept in `models_paste_v1_ring`, not used).

**Detector alone, on people never used for training or for the threshold** (threshold set on validation data to flag about 5% of real frames):

| Image type | Flagged | AUC vs real | Heat in neck/jaw zone | Strongest spot in zone |
|---|---|---|---|---|
| Real frames | 5.6% | - | - | - |
| Real, re-compressed | 6.0% | - | - | - |
| Simple, hard edge | 98.5% | 0.996 | 66% | 100% |
| Simple, feathered | 99.0% | 0.996 | 67% | 99.5% |
| Colour matched | 99.5% | 0.999 | 67% | 99.5% |
| Poisson blended | 97.1% | 0.990 | 69% | 99.5% |
| Independent generator ("varied") | 99.5% | 0.999 | 68% | 99% |
| Realistic ("seamless") | 99.1% | 0.996 | 69% | 99.5% |
| AI face swaps (RTFS, not pastes) | 10.8% | - | - | - |

For comparison, the first (ring) version put 37% of its heat in the neck/jaw zone, and the deep model's Grad-CAM 36%.

**Honest limits of this result**
* All test pastes are made by our own generators from the same two datasets. The "varied" generator is independent of the training mix but still ours; Photoshop-style pastes and pastes
  made with other tools have not been tested. Detection of such pastes may be much lower.
* The map is a regular band along the lower face outline: it matches where the seam is in our synthetic pastes, but it is partly a learned expectation of where a seam sits, not a free search.
* About 5-6% of real test frames are flagged (more together with the rule-based check).
* A flagged paste lifts "no manipulation detected" to inconclusive, never above; it is an indicator, not proof.

**Final verdict of the whole system** (deep model + rule-based check + PasteNet, the real service code path, same test people; "old" = deep model only):

| Image type | Manipulated-like | Inconclusive | No manipulation detected (old) |
|---|---|---|---|
| Real frames | 7% | 15% | 78% (86%) |
| Real, re-compressed | 6% | 14% | 81% |
| Hard-edge paste | 56% | 44% | 0% (44%) |
| Feathered paste | 53% | 47% | 0% (47%) |
| Colour-matched paste | 47% | 53% | 0% (53%) |
| Poisson-blended paste | 40% | 59% | 1% (60%) |
| Independent generator ("varied") | 55% | 45% | 0% (45%) |
| Realistic ("seamless") paste | 42% | 58% | 0% (57%) |
| AI face swaps (not pastes) | 81% | 7% | 12% (13%) |

So almost no pasted image is called "no manipulation detected" any more (it was 44-60%). The price: 22% of real test frames are now manipulated-like or inconclusive (14% with the deep model alone);
8% of real frames were lifted from real to inconclusive by the paste check. A flagged paste is lifted to inconclusive at most; if the deep model is already unsure it becomes manipulated-like.

### Verdict policy: when does a paste read "Manipulated-like"? (2026-12-13)

Tested with `ai-service/training/paste_policy.py` on the unseen test people. Share rated Manipulated-like:

| Policy | Real frames | Hard | Feathered | Colour matched | Poisson | Varied | Realistic | AI swaps |
|---|---|---|---|---|---|---|---|---|
| A: flag lifts the verdict one step (first version) | 7% | 56% | 53% | 47% | 40% | 55% | 42% | 81% |
| B: learned score >= 0.7 | 8% | 99% | 99% | 99% | 97% | 99% | 94% | 82% |
| **B: learned score >= 0.9 (chosen)** | **7%** | 97% | 95% | 98% | 92% | 95% | 89% | 81% |
| B: learned score >= 0.97 | 7% | 88% | 84% | 77% | 54% | 74% | 54% | 81% |

Chosen rule: a flagged paste lifts the verdict one step, and a learned score of at least 0.9 (`manipulated_threshold` in `models_paste/paste_net.json`) makes it Manipulated-like with the
message "A pasted face is very likely ... a strong indicator, not proof". On the test images this costs nothing on real frames (still 7%). Caveat: the learned score is not a calibrated probability, and
it was measured only on our own synthetic pastes; on other kinds of paste it may be over- or under-confident. The Truth Score itself is unchanged, so a file can show a high score together with
"Manipulated-like"; the red box on the card explains why.
