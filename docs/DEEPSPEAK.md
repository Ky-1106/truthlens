# DeepSpeak: using it to test and improve generalisation to unseen generators

Status: **scripts written and tested on synthetic data only. No DeepSpeak file has been downloaded and no DeepSpeak result exists.** Access to
`faridlab/deepspeak_v2` has to be approved for your Hugging Face account first.

## Why

The measured weakness (docs/EVALUATION.md): the model is strong on the manipulation styles it trained on (Celeb-DF, RTFS-10K) and a clip made
with a tool outside both was still scored real. DeepSpeak adds webcam-style videos made with six different synthesis engines
(facefusion, diff2lip, hellomeme, latentsync, liveportrait, memo, per the dataset card), so it can both measure and train for generator variety.

## What the public listing showed (2026-11-17, before approval)

* 25 zip archives of about 4.5\u20136.4 GB each, **133.7 GB in total**, plus `annotations-real.csv`, `annotations-fake.csv`,
  `annotations-split-def.csv` (about 2.3 MB) and a few `examples/*.mp4` (37 MB).
* Because the videos are inside large zips, the downloader reads **single videos out of the remote zips with HTTP range requests**; only the bytes of
  the chosen videos are transferred, and the transfer size is printed (and capped) before anything is downloaded.
* The annotation column names are not known yet; the manifest builder detects common names and has `--inspect` and `--col` overrides.

## Design: hold whole generators out

`ai-service/training/deepspeak.py` builds the manifest with these rules (checked by `tests/test_deepspeak_manifest.py`):

1. Fakes from `--holdout-engines` go to the **test split only**, never to training or validation.
2. People (identities) are split train / val / test (70 / 10 / 20 %); a video whose identities span two splits is dropped, so nobody appears in two splits.
3. Test reals and test fakes both come from test identities. Fakes from the remaining engines in test identities stay in test too, so results separate
   *seen generator, unseen person* from *unseen generator, unseen person*.
4. A fixed seed and per-engine caps (`--max-real`, `--max-fake-per-engine`) choose the subset reproducibly.

`training/deepspeak_eval.py` reports, for any number of models on the same test videos: AUC of real vs all fakes, vs held-out-engine fakes, and vs seen-engine fakes
(bootstrap 95% intervals), the share of each engine flagged at the calibrated threshold, and the false-alarm rate on reals. Model v2 never saw DeepSpeak, so for it
every engine is unseen: that is the baseline to beat.

## Steps (after access is approved and you are logged in to Hugging Face yourself)

All commands use the AI service environment: `ai-service\.venv\Scripts\python.exe`. Never put a token in a command or a file in this repository.

```powershell
# 1. annotations only (about 2 MB)
python scripts\deepspeak_download.py --metadata-only --out "<datasets>\deepspeak\meta" --confirm

# 2. see what the annotations contain; fix column names with --col if the detection is wrong
cd ai-service
.venv\Scripts\python.exe -m training.deepspeak --real-csv "..\..\datasets\deepspeak\meta\annotations-real.csv" `
    --fake-csv "..\..\datasets\deepspeak\meta\annotations-fake.csv" --inspect

# 3. index the zips, build the manifest, print the transfer size, stop (nothing downloaded)
cd ..
ai-service\.venv\Scripts\python.exe scripts\deepspeak_pipeline.py --real-csv <meta>\annotations-real.csv --fake-csv <meta>\annotations-fake.csv `
    --holdout-engines memo liveportrait --max-real 400 --max-fake-per-engine 80 --cap-gb 2

# 4. after you approve the size: download the chosen videos, extract crops, train v3, evaluate against v2
ai-service\.venv\Scripts\python.exe scripts\deepspeak_pipeline.py <same arguments> --confirm-download
```

The pipeline writes `ai-service/models_v3/` (v1 and v2 are never touched), `datasets/deepspeak/per_generator_report.json`, evaluation of v3 on Celeb-DF, RTFS-10K and DeepSpeak,
the 96-pair stress set, and the project's own deepfake clip. Which engines to hold out, and the subset size, are decisions to make after seeing the annotations.

## What would count as success, and what would not

* Success: v3 clearly beats v2 on the **held-out engines** (AUC with intervals that do not overlap) while staying close to v2 on Celeb-DF and RTFS-10K and not raising the false-alarm rate.
* Not evidence of generalisation: better numbers on engines that were in training, or a better score on the project's own clip alone (n = 1).
* Even then the model can miss tools it has not seen; the limitation wording stays.

## Not done / risks

* The annotation schema, the zip layout and the identity fields are unverified until access exists; the first run may need `--col` overrides.
* The range-request reader (`--zip-index`, `--manifest`) is unit-tested only for matching logic; it has not been run against the real gated archives.
* Training time and the GPU limit (4 GB) are as for v2 (about 3 hours end to end).
