# Evaluation: hybrid EfficientNet-B0 + ViT-B/16 on Celeb-DF v2

First real training run, 2026-11-15. Source of every number below: `ai-service/models/test_report.json`,
`calibration.json` and `train_log.jsonl`, produced by `training/train.py`. Test split evaluated ONCE after
training; calibration and checkpoint selection used the validation split only.

## Setup
- Data: Celeb-DF v2, identity-disjoint 70/15/15 split (seed 42), 2,073 cross-split videos dropped.
  Test = 244 videos (135 real, 109 fake), 1,914 face crops.
- Preprocessing: `face-crop-haar-m1.3-224-imagenet-v1` (Haar detector, 8 frames per video).
- Training: 3 head epochs + 5 partial-fine-tune epochs (12,000 balanced samples each), batch 16 x accum 2,
  AdamW, FP32 on a GTX 1650. Best checkpoint = partial epoch 5 (val AUC 0.896).
- Calibration: temperature scaling on validation (T = 3.14); ECE 0.124 -> 0.044
  (1,757 validation frames).

## Test results (Celeb-DF v2 test split, threshold 0.5 on calibrated probability)
| Level | n | Accuracy | Precision | Recall | F1 | ROC-AUC | Confusion [[TN,FP],[FN,TP]] |
|---|---|---|---|---|---|---|---|
| Frame | 1914 | 0.890 | 0.876 | 0.881 | 0.879 | 0.954 | [[937, 108], [103, 766]] |
| Video (mean of frames) | 244 | 0.914 | 0.907 | 0.899 | 0.903 | 0.973 | [[125, 10], [11, 98]] |

Decision bands (video level, t_low 0.216 / t_high 0.647): 26.6% of videos are
Inconclusive; accuracy on the remaining decided videos is 97.2%.
Latency: 50.3 ms median per face crop (p95 52.6 ms), model only, GTX 1650, FP32.

## Video-level aggregation strategies (PRD 7.4)
Source: `ai-service/models/aggregation_report.json`, produced by `python -m training.aggregation_eval`. Per-frame calibrated probabilities (8 frames per
video) combined five ways; the decision threshold is chosen on the **validation** split (Youden) and applied unchanged to the **test** split. 95% intervals are
bootstrap percentiles over videos (1,000 resamples). Test = 244 videos, validation = 224 videos.

| Strategy | Val AUC | Threshold (from val) | Test AUC [95% CI] | Test accuracy [95% CI] |
|---|---|---|---|---|
| mean (service default) | 0.929 | 0.373 | 0.973 [0.955, 0.989] | 0.906 [0.869, 0.939] |
| median | 0.930 | 0.401 | 0.968 [0.947, 0.985] | 0.914 [0.881, 0.947] |
| max | 0.901 | 0.720 | 0.960 [0.936, 0.981] | 0.893 [0.852, 0.930] |
| mean of top 3 frames | 0.918 | 0.496 | 0.971 [0.952, 0.988] | 0.893 [0.852, 0.930] |
| fraction of frames above 0.5 | 0.892 | 0.286 | 0.969 [0.946, 0.989] | 0.926 [0.893, 0.955] |

**Conclusion:** the intervals overlap almost completely, so there is no evidence that any alternative beats the mean. The service keeps the PRD baseline
(mean calibrated probability). This also replaces the earlier rough "+/-3.5 points" estimate with a measured interval: video-level accuracy 0.906
[0.869, 0.939] at the validation-chosen threshold (0.914 at the fixed 0.5 threshold used in the table above). Caveat: the crops hold 8 frames per video; the service
samples up to 16 and that setting was not evaluated.

## Validation curve (frame-level AUC)
head 0.694 / 0.746 / 0.742, then partial 0.811 / 0.885 / 0.889 / 0.892 / 0.896. Training loss fell from 0.543 to 0.075
while validation loss stayed roughly flat (0.66-0.87): the model fits the training identities much better than
unseen ones. Early stopping did not trigger; the best epoch was the last.

## PDF path check (not a PDF benchmark)
60 test face crops (30 real, 30 fake) were embedded one per page in a PDF, rendered at the service's 100 DPI, re-detected and re-cropped, then scored
(`one-off script`). A face was re-detected on 60/60 pages. Accuracy at 0.5: **0.883 direct vs 0.867 via PDF**; false-positive rate on real faces **0.10 both ways**;
mean p(manipulated) real 0.190 vs 0.178, fake 0.780 vs 0.764. So rendering a page does not meaningfully change the scores in this idealised setup
(large clean faces on blank pages). It says nothing about scanned documents, small or rotated photos, or document-specific manipulations. About 1 in 10 real
faces is flagged manipulated-like even without any PDF involved.

## Stress test: unseen modern face swaps (RTFS-10K), 2026-11-16
Source: `ai-service/models/stress_report_rtfs.json` from `python -m training.stress_eval`. Evaluation only; **nothing was tuned or trained on this set**; decision bands
are the Celeb-DF validation calibration. Data: 96 real YouTube clips (CC-licensed) and 96 fakes made from those same clips with modern face-swap tools
(48 inswapper, 48 uniface), from RTFS-10K (key0303/rtfs-10k, CC BY-SA 4.0), seed 7, one fake per real clip. Pipeline identical to the live service
(16 frames per video, Haar face crop, mean of calibrated frame probabilities). All 192 videos had a usable face.

| Measure | Celeb-DF test (in-distribution, 8 frames) | RTFS stress test (unseen, 16 frames) |
|---|---|---|
| Video ROC-AUC | 0.973 [0.955, 0.989] | **0.721 [0.651, 0.794]** |
| Fakes flagged Manipulated-like | about 0.90 (recall at 0.5) | **0 / 96 = 0.00 [0.00, 0.04]** |
| Fakes answered "No manipulation detected" | - | 79 / 96 = 0.82 [0.73, 0.89] |
| Fakes answered Inconclusive | - | 17 / 96 |
| Real videos flagged Manipulated-like | about 0.07 (10 / 135) | 0 / 96 = 0.00 [0.00, 0.04] |
| Mean p(manipulated), real / fake | - | 0.044 / 0.128 |

Per generator (flagged Manipulated-like): inswapper 0 / 48, uniface 0 / 48. (95% intervals are Wilson for rates, bootstrap over videos for AUC.)

**Reading:** the model's ranking carries some signal on unseen swaps (AUC 0.72: fakes score a little higher than reals) but at the service's decision
bands it detects none of them and calls most "No manipulation detected". Behaviour on this domain is "everything looks real", which also gives zero
false alarms. The earlier user-supplied deepfake (mean p 0.142) sits right at the typical value for these fakes (0.128), so it is a typical miss
rather than an outlier. The in-distribution Celeb-DF numbers must not be quoted as general deepfake-detection performance.

Caveats: one family of generators (both are InsightFace-based swappers); short YouTube clips in video-call-like framing; 96 pairs; 16 vs 8 frames differ
from the Celeb-DF evaluation (no 16-frame Celeb-DF run exists); no cross-check against any other detector. Thresholds were deliberately NOT adjusted
on this set (that would be tuning on the test data).

## Known failure case: an unseen, high-quality deepfake (2026-11-16)
A user supplied a deepfake they know to be fake (a screen recording of a social-media short, 518x848, 21.7 s, H.264 about 1.5 Mbit/s, platform UI
overlaid). The service answered **Real-like, authenticity score 86** (mean p(manipulated) 0.14; per-frame p between 0.02 and 0.43; no frame at or above
0.5; 3 of 15 scored frames fell in the Inconclusive band). This is a **false negative** and a real limitation of the model, not a software fault.

What was checked:
- The face detector and crops were fine: 15 of 16 sampled frames had a large (about 45-60% of frame width), frontal, well-lit face crop.
- Compression is **not** the main explanation. Known-fake test crops degraded with JPEG and down-scaling (120 fake + 120 real test crops, one run):

  | Degradation | Fakes detected (p >= 0.5) | Real faces flagged | Mean p fake |
  |---|---|---|---|
  | none | 0.90 | 0.09 | 0.802 |
  | JPEG q70 | 0.91 | 0.08 | 0.785 |
  | JPEG q40 | 0.88 | 0.10 | 0.786 |
  | JPEG q20 | 0.80 | 0.08 | 0.699 |
  | down-scale x0.5 | 0.88 | 0.10 | 0.769 |
  | down-scale x0.35 + JPEG q40 | 0.91 | 0.22 | 0.777 |

- Most likely cause (a hypothesis, not proven): domain shift. The model learned the artefacts of Celeb-DF v2 face swaps (2020-era, 59 identities) and
  this deepfake comes from a different, much higher-quality pipeline. Cross-dataset drops of this kind are well documented for detectors trained on one dataset.
  Screen-recording overlays, a different aspect ratio and a different generator were not isolated individually.

Consequences for any claim: the in-distribution numbers above (video AUC 0.973) must never be described as general deepfake-detection performance.
A "Real-like" verdict means only "this model found none of the artefacts it was trained on". n = 1 video; no rate of such failures has been measured yet.
Planned evidence: FaceForensics++ (access requested) and a small set of unseen public deepfakes as a stress-test set, evaluated but not trained on.

## Limitations (must accompany any claim)
- Single dataset, same manipulation family as training. Test is identity-disjoint but NOT cross-dataset; do not
  claim generalisation. FaceForensics++ evaluation is pending (access requested).
- Small sample: 244 test videos (109 fake). With n = 244, a 91% accuracy has roughly +/-3.5 points of 95%
  sampling uncertainty (normal approximation; no bootstrap done yet). Validation had only 84 fake videos, so
  thresholds and calibration are noisy.
- Test AUC (0.954 frame, 0.973 video) exceeds validation AUC (0.896): another sign the small splits are noisy.
- Haar face detection; frames without a face are skipped (1.9% in extraction). Content without a face cannot be scored.
- Video-level confidence is derived from the mean calibrated frame probability and is not separately calibrated.
- One seed, one run: no variance across seeds was measured.
- Evaluation used 8 sampled frames per video, but the service samples up to 16 (`AI_VIDEO_SAMPLE_FRAMES`). Metrics were not re-measured at 16 frames; either set the service to 8 or re-evaluate before quoting video-level numbers for the live service.

## Live-stack sanity check (not a metric)
Six test-split videos (one identity: 3 real, 3 fake) went through extension API -> Java -> Python -> trained model.
Result: 2 decisive and correct (1 real as Real-like, 1 fake as Manipulated-like), 4 Inconclusive (scores 35.9-61.8).
Six videos prove the pipeline works end to end; they say nothing about accuracy.

## Model v2: retrained on Celeb-DF + RTFS-10K (2026-11-16/17), now the live model

Source: `ai-service/models_v2/{test_report,eval_celebdf_test,eval_rtfs_test,stress_report_rtfs}.json` and
`models/eval_rtfs_test_v1.json`. Training: 11 epochs (staged), 188 minutes end to end on a GTX 1650; best validation
AUC 0.940 (v1: 0.899). Same identity-disjoint rules as v1; the 96-pair stress clips were excluded from training.
Calibration (T = 2.65) and decision bands were fitted on validation only. Live model version `hybrid-effb0-vitb16-ae7dc65c66`.

| Test (video level) | v1 | v2 |
|---|---|---|
| Celeb-DF test: ROC-AUC / accuracy | 0.973 / 91.4% | 0.957 / 89.8% |
| RTFS held-out test: ROC-AUC / accuracy | 0.661 / 46.2% | 0.989 / 89.8% |
| 96-pair stress set: ROC-AUC | 0.721 | 0.981 (95% CI 0.965-0.992) |
| Stress set fakes flagged MANIPULATED-LIKE | 0 / 96 | 82 / 96 (85%) |
| Stress set fakes called REAL-LIKE | 79 / 96 | 8 / 96 |
| Stress set real videos flagged MANIPULATED-LIKE | 0 / 96 | 3 / 96 |

Both RTFS generators (inswapper, uniface) are flagged at the same rate, 41 / 48 each.

Honest reading:
- v2 is much better on RTFS-style swaps and slightly worse on Celeb-DF (about 1.5 points of accuracy).
- The stress set shares generators with the RTFS training data (different clips), so it measures generalisation across
  clips, not across generators.
- A team-made deepfake clip ( made with a tool outside both datasets) is still scored REAL-LIKE,
  p = 0.076 (v1: 0.142). Retraining did not fix generalisation to unseen generators.
- The 1.5-point Celeb-DF drop and the 3 / 96 false flags are single runs on small samples; no repeated-seed variance was measured.


## Model v3: retrained with FaceForensics++ c23 (2026-11-22/23), NOT adopted

Source: `ai-service/models_v3_ffpp/` (`test_report.json`, `eval_*.json`, `stress_report_rtfs.json`, `train_log.jsonl`, `calibration.json`) and
`datasets/faceforensics/per_method_report.json`. Training: Celeb-DF + RTFS-10K + a FaceForensics++ c23 subset (250 videos per set from the first 250 files of
original, Deepfakes, Face2Face, FaceSwap, NeuralTextures, FaceShifter; 1,072 usable after the official splits), same recipe and seed as v2 (3 head + 8 partial epochs,
174 minutes end to end). Official FaceForensics++ splits; **NeuralTextures and FaceShifter held out for test only**. Best validation AUC 0.920 (v2: 0.940; different
validation set). Calibration T = 2.39, t_low = 0.19, t_high = 0.569, ECE 0.104 -> 0.06 on validation.

| Test (video level) | v2 (live) | v3 |
|---|---|---|
| Celeb-DF: AUC / accuracy | 0.957 / 89.8% | 0.948 / 86.9% |
| RTFS-10K: AUC / accuracy | 0.989 / 89.8% | 0.988 / 91.4% |
| FaceForensics++ test (216 videos), all methods: AUC | 0.711 [0.607, 0.803] | 0.702 [0.612, 0.788] |
| FaceForensics++, held-out methods (NeuralTextures, FaceShifter): AUC | 0.716 [0.606, 0.813] | 0.693 [0.591, 0.788] |
| FaceForensics++, seen methods (Deepfakes, Face2Face, FaceSwap): AUC | 0.708 [0.605, 0.806] | 0.708 [0.618, 0.797] |
| FaceForensics++ real videos flagged at t_high | 2.8% | 19.4% |
| 96-pair stress set: AUC / fakes flagged / real flagged | 0.981 / 82 / 3 | 0.982 / 78 / 2 |
| Project's own deepfake clip, mean p | 0.076, real-like | 0.153, real-like |

Honest reading:
- **No evidence that FaceForensics++ improved generalisation.** On held-out methods v3 is not better than v2 (intervals overlap heavily), and even on the seen methods the AUC is only 0.708.
- v3 flags far more FaceForensics++ fakes (42-53% per method against 8-11%) but also 19% of real videos, so its decisions moved, its ranking did not improve.
- The share flagged is nearly identical for every method (42% for a trained and a held-out one), so the detector may be reacting to the target video rather than the manipulation (hypothesis, not tested). Fakes of one target video from different methods look alike.
- Possible limits: only 170 training videos per method, c23 compression, FaceForensics++ has no person labels (the same person can occur in different splits), 36 test videos per method (wide intervals), one run, one seed.
- The project's own clip is still scored real-like. Model v2 stays the live model; v3 is kept in `models_v3_ffpp` for reference.

## Run 4: self-blended images (v4), 2026-12-10: not adopted

Same data as v2 (Celeb-DF + RTFS-10K) plus self-blended fakes made from real faces (`ai-service/training/sbi.py`, a landmark-free
approximation of Shiohara & Yamasaki 2022) and stronger compression/blur/noise augmentation. `scripts/sbi_pipeline.py`, 11 epochs,
141 minutes including tests. Model in `ai-service/models_v4_sbi`. Video level; binary metrics at 0.5.

| Test | v2 (live) | v4 |
|---|---|---|
| Celeb-DF test ROC-AUC | **0.957** | 0.900 |
| Celeb-DF real videos flagged (of 135) | **13** | 29 |
| RTFS-10K test ROC-AUC | 0.989 | 0.989 |
| Stress set ROC-AUC | 0.981 | 0.981 |
| Stress set fakes flagged by service verdict (of 96) | **82** | 64 |
| Stress set real flagged (of 96) | 3 | **0** |
| FaceForensics++ ROC-AUC, corrected crops (unused in training by both) | 0.700 | 0.741 (intervals overlap) |
| FaceForensics++ fakes caught at 0.5 (of 180) | 25 | 92 |
| FaceForensics++ real flagged at 0.5 (of 36) | **1** | 7 |
| Project team's own deepfake, p(manipulated) | 0.076 (real-like) | 0.101 (real-like) |

**Decision: keep v2.** v4 loses clearly on Celeb-DF, its gain on FaceForensics++ is within the uncertainty, and it still misses the own clip.

## Correction (2026-12-10): FaceForensics++ crops had overwritten each other

`training/extract_frames.py` named crops after the video file name only. FaceForensics++ uses the same file name for every
manipulation method, so crops from different methods overwrote each other and the earlier per-method and FaceForensics++ numbers
(v2 and v3) were computed on mixed images. Celeb-DF and RTFS-10K crops have unique names and are not affected. The naming now includes
a hash of the folder path, and the FaceForensics++ **test** faces were re-extracted (`datasets/faceforensics/crops_fixed_test`).

Corrected test results (replace the earlier FaceForensics++ figures):

| Model | AUC all methods | AUC held-out methods (NeuralTextures, FaceShifter) | AUC Deepfakes/Face2Face/FaceSwap | Real flagged at 0.5 |
|---|---|---|---|---|
| v2 | 0.700 | 0.723 | 0.685 | 3% |
| v3 (trained with FF++) | 0.816 | 0.689 | 0.900 | 28% |
| v4 | 0.741 | 0.711 | 0.761 | 19% |

The earlier conclusion that adding FaceForensics++ (v3) did not improve its held-out methods still holds. v3 does better on the methods it
trained on than previously reported. v3 was trained on the colliding crops, so its training data had less variety than intended.

## Pasted-face check (2026-12-12, updated 2026-12-13)

Face/neck seam analysis added to the pipeline; method, test set and results in `docs/PASTED_FACE.md`. On held-out synthetic pasted-face tests it flags 97% (hard edge),
72% (feathered), 52% (colour matched) and 57% (independent generator) of assessable images at about 4% false flags on real frames. The Celeb-DF, RTFS-10K and stress-set
figures above are for the deep model alone and are unchanged (run with `AI_SEAM_ANALYSIS=0` to reproduce them exactly).

2026-12-13: a learned paste detector was added for realistic pastes; on unseen people it flags 97-99% of our synthetic pastes and about 5-6% of real frames. Final verdicts for every image type are in `docs/PASTED_FACE.md`.
