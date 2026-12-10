# Training runbook (Celeb-DF v2, hybrid EfficientNet-B0 + ViT-B/16)

Status as of 2026-11-15: **the first full training run completed** (about 80 minutes). Results and caveats are in
`docs/EVALUATION.md`. The checkpoint is `ai-service/models/hybrid_best.pt` (git-ignored). The commands below remain the
reproduction recipe.

## What exists (outside the repo, in `<datasets>\celeb-df-v2\`)

| Item | State |
|---|---|
| `Celeb-DF-v2.zip` (9.27 GB) | downloaded; listing checked (590 real, 5,639 fake, 300 YouTube-real, official test list) |
| `extracted/` | all 6,530 files extracted, CRC verified, no unsafe paths |
| `manifest.json` | identity-disjoint split, seed 42; 59 celebrity identities; 2,073 of 6,529 videos dropped (span splits). train 614 real / 3,373 fake, val 140 / 84, test 136 / 109 videos |
| `crops/` + `crops/frames.csv` | 34,971 face crops (8 frames per video, Haar detector, margin 1.3, 224 px); 670 frames had no face (1.9%). train 4,778 real / 26,522 fake, val 1,091 / 666, test 1,045 / 869 frames |

Preprocessing version: `face-crop-haar-m1.3-224-imagenet-v1`. Manifest sha256 `bf73d1e0...f99c8`.

## Measured speed on the GTX 1650 (4 GB), FP32

| | |
|---|---|
| Data loading, 4 workers | 65 images/s |
| Training, head stage | 30 images/s |
| Training, partial stage | 24 images/s |
| Validation / inference | 32 images/s; ~50 ms per single crop |
| Peak GPU memory | ~1 GB |

**Use FP32.** FP16 autocast is ~3x slower on GTX 16-series (no tensor cores); `--precision auto` already picks FP32 there.

## Resume: full training (~70-75 minutes)

Run from `<repo>\ai-service`, keep the laptop plugged in and awake:

```powershell
$env:HF_HUB_DISABLE_SYMLINKS_WARNING="1"
.\.venv\Scripts\python.exe -u -m training.train `
  --frames-csv "<datasets>\celeb-df-v2\crops\frames.csv" `
  --out-dir models --dataset-name celebdf-v2 `
  --epochs-head 3 --epochs-partial 5 --batch-size 16 --accum 2 `
  --workers 4 --samples-per-epoch 12000 --patience 3 --seed 42
```

Outputs in `ai-service/models/` (git-ignored weights): `hybrid_best.pt`, `calibration.json`,
`train_log.jsonl`, `test_report.json`. Calibration is fitted on VALIDATION only; the TEST split is
evaluated once at the end. A report is only quotable when `claim_allowed` is true.

Then run the service with the real model:

```powershell
$env:AI_INFERENCE_MODE="model"; $env:AI_MODEL_DIR="models"
```

## Honest limitations to carry into the report

- Validation has only 84 fake videos and test only 109 (identity-level split is strict), so metrics have wide uncertainty; report confidence intervals or at least the counts.
- Haar face detection is the weak option; YuNet (`AI_FACE_MODEL`) would need its small ONNX file.
- Video-level confidence is derived from the mean calibrated frame probability and is not separately calibrated.
- Celeb-DF-trained models generalise poorly to other manipulation types; evaluate on FaceForensics++ (access requested) before any generalisation claim.
