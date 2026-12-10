# Explainability (Phase 4)

Two separate explanation methods, never mixed up (PRD 7.1, 12):

| Method | Branch | What it shows | Label shown to users |
|---|---|---|---|
| Grad-CAM | EfficientNet-B0 (local / CNN) | Spatial regions of the final 7x7 feature map that **raised the manipulated-like logit** (the ViT branch is held constant) | "Grad-CAM · EfficientNet-B0 (local features)" |
| Attention rollout | ViT-B/16 (global) | Where the CLS token attended across layers (Abnar & Zuidema): heads averaged, identity added, layers multiplied | "Attention rollout · ViT-B/16 (global features)". Never called Grad-CAM; the UI says attention "does not necessarily mean influence" |

Implementation: `ai-service/app/explainability/` (`gradcam.py`, `attention.py`, `render.py`). Grad-CAM is implemented directly
(pytorch-grad-cam would pull in `opencv-python` and clash with `opencv-python-headless`). timm's fused attention is switched off only while
recording attention and always restored.

## What is produced
- Only in MODEL mode, only for **scored** items (a face was found), and only for the `AI_MAX_EXPLAINED` (default 3) most suspicious items
  (highest p(manipulated)); never in MOCK mode.
- Three 224x224 PNGs per explained face: the exact face crop the model saw, the Grad-CAM overlay, the attention overlay (JET colour map, 45% blend).
- Python returns them base64 in the internal response; Java validates they are real PNGs (<= 2 MB), stores them under random names in temporary storage
  (`<temp>/truthlens-uploads/artifacts/<analysisId>/`), records references in `analysis_artifact`, and serves them at
  `GET /api/v1/analyses/{id}/items/{sequence}/explanations/{face|gradcam|attention}` with `Cache-Control: no-store` and `X-Content-Type-Options: nosniff`.
- Images are deleted with the analysis (user delete or 24 h expiry). Unknown URLs/kinds return 404 (a catch-all handler used to turn these into 500s; fixed in this phase and covered by a test).

## Validation on the trained model (real Celeb-DF test crops; NOT a claim about the model's accuracy)
Script: one-off analysis, numbers below are from this run (40 test fakes for the deletion test, 20 for the randomisation check).

1. **Randomisation sanity check** (Adebayo et al. 2018): maps from the trained model vs a model with re-initialised weights.
   Mean Spearman correlation: Grad-CAM **-0.07** (head re-initialised), attention rollout **0.10** (ViT fully random).
   Both are near zero, so the maps depend on the learned weights (they are not just edge detectors or a fixed prior).
2. **Deletion test** (Gaussian-blur 20% of the face, 40 test fakes, baseline mean p(manipulated) 0.769). Mean drop in p(manipulated):

   | Blurred region (20% of the face) | Grad-CAM | Attention rollout |
   |---|---|---|
   | Most highlighted | +0.037 | -0.028 |
   | Same shape moved to random places (5 draws) | -0.010 | +0.031 |
   | Least highlighted | -0.067 | +0.109 |

   **Grad-CAM:** ordering is in the expected direction (highlighted > random > least-highlighted) but the effect is small.
   **Attention rollout:** ordering is the opposite: blurring the least-attended regions hurt the score most. Attention shows where the transformer
   looked, not what drove the verdict, so it must not be presented as evidence. The UI notice says so.
   An earlier version of this test used a pixel-shuffled random baseline; that scattered the blur and was an unfair comparison, so it was replaced.
3. **Visual inspection** (6 test faces): Grad-CAM concentrates on the jaw/chin area, plausible for face swaps (blend boundary), but it also lights up on
   real faces, so it is not a standalone "fake" indicator. Attention rollout shows isolated hot spots rather than coherent regions (a known ViT behaviour).

## Limitations
- Heat maps are explanations of one model's computation, not proof of manipulation, and can be wrong or misleading.
- Blur-deletion has its own bias (blurred regions look unusual to the model); one test, one model, 40 images, no confidence intervals.
- Resolution is 7x7 for Grad-CAM (upsampled), 14x14 for attention: fine detail is not resolved.
- Only face crops are explained. Frames without a detectable face have no heat map.
