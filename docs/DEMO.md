# Demo script (about 8 minutes)

Goal: show a finished, working system and be honest about what it can and cannot do. Do a full run-through the day before.

## Before the demo (15 minutes earlier)

1. Plug in the laptop and set the power mode to best performance (the GPU throttles on battery).
2. `powershell -ExecutionPolicy Bypass -File scripts\dev-start.ps1`, wait about 40 seconds.
3. Open `http://localhost:8081/api/v1/health`: expect `UP` and `"modelLoaded":true`.
4. `python scripts\smoke_test.py --image <face.png> --video <clip.mp4> --pdf <doc.pdf>`: expect all checks to pass.
5. Load `extension\dist` in the browser and pin the TruthLens icon.
6. Keep these samples in one folder: one real photo with a face, one RTFS fake clip that the model flags (for example a file from `datasets\stress-rtfs\videos\inswapper`), one real clip, one PDF with photos, and your own deepfake clip (used in step 7 on purpose).
7. Close other heavy programs. Have `docs/EVALUATION.md` open in another tab.

## Flow

| # | Do | Say |
|---|---|---|
| 1 | Show the architecture slide (extension, Java API, Python AI service, PostgreSQL, all local). Open the health URL. | Three services on localhost; the media never leaves the machine. Uploads are kept in a temporary folder and deleted when processing finishes. |
| 2 | Open the popup, drop in the real photo. | The consent prompt comes first. The result is a score, a risk band and a plain-language explanation. It says "No manipulation detected", never "authentic". |
| 3 | Open the heat maps for that image. | Grad-CAM from the CNN branch and attention rollout from the ViT branch show where the model looked. These are explanations of the model, not proof. |
| 4 | Upload the RTFS fake clip. | A 16-frame timeline: each frame has its own score, and the clip result combines them. A flagged clip is "manipulation-like", not a verdict. |
| 5 | Upload the PDF. | Pages are rendered and each embedded face is analysed. PDFs are a secondary path, and the model was not trained on rendered pages. |
| 6 | Open the forensic report; download the JSON and PDF. Run `python scripts\verify_report.py <file.json>`. | The report carries a SHA-256 fingerprint. Change one character and the check says MISMATCH. It detects tampering with the report; it is not a digital signature. |
| 7 | Right-click an image on a web page, choose **Analyse with TruthLens**. | This needs a per-site permission that the user grants; the extension has no standing access to browsing. |
| 8 | Upload **your own deepfake clip**. It scores real-like. | Say this yourself before anyone asks: the model detects the face-swap styles it was trained on (Celeb-DF and RTFS). A tool outside that training set can fool it, and this clip is an example. This is why every result carries a limitations notice. |
| 9 | Show the History tab, delete an item, confirm it is gone. | Users control their data. |
| 10 | Show `docs/EVALUATION.md` and `docs/SECURITY.md`. | The numbers below, the probe and the dependency audit. |

## Numbers to quote (all from `docs/EVALUATION.md`; do not round up)

* Celeb-DF test (video level): ROC-AUC 0.957, accuracy 89.8%.
* Held-out RTFS test: ROC-AUC 0.989, accuracy 89.8%.
* 96-pair stress set from the RTFS generators: 82 of 96 fakes flagged, 3 of 96 real videos wrongly flagged.
* Previous model (trained on Celeb-DF only) on the same stress set: 0 of 96 flagged. This is the measured effect of retraining.
* Latency on the GTX 1650 laptop: image about 0.5 s, 16-frame video about 6 s, 3-page PDF about 1.3 s (`docs/PERFORMANCE.md`).

## Questions to expect

| Question | Honest answer |
|---|---|
| "Does it detect all deepfakes?" | No. It is reliable on the styles it was trained on and unreliable on unseen generators; the project shows that measurement instead of hiding it. |
| "Why did your own deepfake pass?" | Its generator is outside the training data. More diverse training data (for example DeepSpeak) is the next step. |
| "Is the result legal proof?" | No. Results are indicative model outputs, and the report says so. |
| "Why not a bigger model or the cloud?" | The brief is local and private; the hardware is a 4 GB GPU. |
| "What about audio, GIF, other formats?" | Out of scope for V1 (GIF is rejected by design). |
| "How do you know the model is not just memorising?" | Splits are identity-disjoint, calibration and thresholds use validation data only, the test set was scored once, and the stress set was excluded from training. |

## If something fails live

* Popup shows DOWN: run `scripts\dev-start.ps1`, wait 40 s, reopen the popup.
* The first analysis is slow: the model is warming up; the second will be fast.
* Anything else: show the smoke-test output and the automated test counts (97 backend, 87 AI service, 93 extension) instead.
