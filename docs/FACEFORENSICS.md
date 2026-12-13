# FaceForensics++ (c23) run, added 2026-11-22

Access to FaceForensics++ was granted to the project owner, who accepted the FaceForensics terms of use for this academic project.
Data location (outside the repository, never to be committed or redistributed): `<datasets>\faceforensics\`.

## What was downloaded

* Downloader: the official `faceforensics_download.py` supplied with the access (kept unmodified next to the data), run with `--server EU2`
  (the default server's port 8100 is blocked on this network), `-c c23 -t videos -n 250`, for the sets `original`, `Deepfakes`, `Face2Face`,
  `FaceSwap`, `NeuralTextures`, `FaceShifter`: the first 250 files of each (1,500 videos, estimated 5 GB).
* The three official split files (`train.json`, `val.json`, `test.json`, about 15 KB) from the FaceForensics GitHub repository.

## Design (same idea as docs/DEEPSPEAK.md)

* `ai-service/training/faceforensics.py` builds the manifest from the files that exist, using the **official splits** (video-id pairs; a fake is used only if
  both its videos are in the same split).
* **NeuralTextures and FaceShifter are held out**: they appear in the TEST split only. Train and validation use Deepfakes, Face2Face and FaceSwap.
* `scripts/faceforensics_pipeline.py`: manifest -> face crops (8 per video) -> merge with Celeb-DF and RTFS-10K -> train `models_v3_ffpp` (same recipe as v2)
  -> evaluate on Celeb-DF, RTFS-10K and FaceForensics++ -> per-method comparison of v2 and v3 -> the 96-pair stress set and the project's own clip.
* Known risk: FaceForensics++ has no person labels, so the same person can appear in videos of different splits.

## Status

Done (2026-11-23). 1,500 videos downloaded (2.6 GB); pipeline completed in 174 minutes. **Result: v3 does not beat v2** (see docs/EVALUATION.md, section on v3): held-out-method AUC 0.693 against 0.716, seen-method AUC 0.708 against 0.708, more false alarms (19% of real FaceForensics++ videos). v2 stays live.

**Correction (2026-12-10):** a file-naming bug made crops from different methods overwrite each other; the figures above are superseded
by the corrected table in `docs/EVALUATION.md`.
