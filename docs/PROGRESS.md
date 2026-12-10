# Development progress

| Phase | Status |
|---|---|
| 0 Foundation | **Built and verified natively; awaiting approval.** Docker removed from the project (see decision below) |
| 1 Extension + Java | **Verified (backend, extension, Chrome); awaiting approval** |
| 2 Python AI service | **Verified (Python, Java, extension, live stack, Chrome); awaiting approval** |
| 3 Model | **Trained and evaluated once on Celeb-DF v2 test (see docs/EVALUATION.md); live-stack check passed (MODEL mode, real checkpoint); approval pending** |
| 4 Explainability | **Built and verified (Python, Java, extension, live stack, real browser UI); awaiting approval** |
| 5 Video and PDF results | **Built and verified (Python, Java, extension, live stack, real-browser UI); awaiting approval** |
| 6 Results and reports | **Built and verified (Java, extension, live stack, PDF inspected); awaiting approval** |
| 7 Testing and deployment | **Built and verified; awaiting approval**: security, smoke test, benchmarks, docs, clean-copy setup check, automated Edge end-to-end run. Open: manual Edge items (right-click, video/PDF), another physical machine (see Phase 7 log) |

## Phase 0 verification (actual results, 2026-11-14)

| Check | Result |
|---|---|
| `ai-service` pytest (Python 3.11.x venv) | 3 passed |
| `extension` vitest | 2 passed |
| `extension` `tsc --noEmit` + `vite build` | succeeded; `dist/` contains manifest.json, popup.html, assets |
| `backend-java` `mvn test` (Maven 3.9.9, JDK 24 locally, `--release 21`) | 3 passed. First run failed because Mockito/Byte Buddy does not support JDK 24; fixed with a surefire `argLine` flag in pom.xml |
| Native run (no Docker): AI service :8000 + backend :8081 | Backend health returned UP with aiService UP, modelLoaded false |
| Built popup rendered over http (vite preview) against live backend | Shows Backend UP, AI service UP, model "Not available yet"; no console errors |
| Extension loaded via chrome://extensions | Chrome: loaded OK (user screenshots: v0.1.0, enabled, host access localhost:8080/8081). Popup in Chrome confirmed by user screenshot (Backend UP, AI service UP, model Not available yet). Edge not yet tested |

## Phase 1 verification (actual results, 2026-11-14)

| Check | Result |
|---|---|
| `backend-java` `mvn test` | 33 passed (upload validator 12, service 9, controller 9, health 3) |
| `extension` vitest | 23 passed (validation 10, API client 5, popup 8) |
| `extension` `tsc` + `vite build` | succeeded |
| End-to-end (curl, live backend :8081 + PostgreSQL 17 + Flyway) | Passed: valid PNG and PDF -> 201 QUEUED; no consent -> 400; renamed .exe and GIF -> 415; missing file / bad id -> 400; GET, list and DELETE (204 then 404) work; stored file removed on delete |
| Extension upload flow in Chrome | Passed (user screenshot): PNG upload -> Queued card with honest no-engine note, no score, system status UP/UP/Not available yet |

Phase 1 scope notes: context-menu integration (needs the `contextMenus` permission and a background worker) is deferred to a later phase so permissions stay minimal. Jobs stay `QUEUED`; the UI states that no analysis engine is connected and shows no score. Image decodeability beyond header checks, video duration and PDF page limits are enforced by the AI service in Phase 2.

## Phase 2 verification (actual results, 2026-11-14)

| Check | Result |
|---|---|
| `ai-service` pytest (Python 3.11) | 39 passed (health/config 4, media pipeline 19, inference API 16) using real generated PNG/JPEG/WEBP, MP4, WEBM and PDF files |
| `backend-java` `mvn test` | 46 passed (+13: AI client 6, processor 5, service +2) |
| `extension` vitest + build | 25 passed; build succeeded |
| Live stack (Chrome-independent, curl), Java -> Python -> PostgreSQL | PNG: 1/1, MOCK. 120-frame MP4: 16 frames sampled with timestamps. 12-page PDF: 10 pages analysed, 2 skipped and reported (10 of 12). Corrupted MP4: FAILED `CORRUPTED_MEDIA` with message. All temp files deleted afterwards (backend and AI) |
| AI mode `none` | Job FAILED `MODEL_NOT_AVAILABLE` (no result produced) |
| AI service stopped | Job FAILED `AI_SERVICE_UNAVAILABLE` |
| Extension MOCK display in Chrome | Passed (user screenshot): Completed + MOCK badge, warning banner, placeholder-value wording, coverage line. Found a duplicated 'MOCK RESULT' prefix; fixed and covered by a test |

Bug found and fixed during live testing: the 224 center-crop made every PDF page produce the same model input (all identical scores). PDF pages are now resized whole; a regression test covers it.

Not done / limits: no real model (Phase 3); face detection not implemented; Grad-CAM / attention not implemented (Phase 4); video timeline and PDF page UI are a simple expandable list (full UI in Phase 5); the model interface is defined and exercised only by the mock.

## Phase 3 status (2026-11-15)

| Check | Result |
|---|---|
| `ai-service` pytest (CUDA torch 2.5.1) | 72 passed (new: calibration, Celeb-DF splitter, faces, hybrid model, MODEL inference path, precision) |
| `backend-java` `mvn test` | 46 passed (nullable scores, scored-item counts) |
| `extension` vitest + build | 27 passed; build succeeded |
| GPU smoke test (SYNTHETIC data, pretrained weights, GTX 1650) | Passed end to end: train, calibrate, evaluate, checkpoint load. Report stamped claim_allowed=false |
| Celeb-DF v2 | Downloaded, CRC-verified, identity-level split and face-cropped (details in docs/TRAINING.md) |
| Real training | **Done 2026-11-15.** Test (Celeb-DF v2, 244 videos): video-level accuracy 0.914, F1 0.903, ROC-AUC 0.973; frame-level AUC 0.954. Same-dataset only, small test set; see docs/EVALUATION.md for limits |

Found and fixed: FP16 is ~3x slower than FP32 on GTX 1650 (auto FP32); calibration temperature floor; huggingface_hub pin; checkpoint metadata must be plain types for safe loading.

## Phase 4 verification (actual results, 2026-11-16)

| Check | Result |
|---|---|
| `ai-service` pytest (CUDA torch) | 84 passed (+12 explainability: Grad-CAM, rollout known-answer test, side-effect checks, API) |
| `backend-java` `mvn test` | 62 passed (+16: artifact store, image serving/headers, deletion, 404 handling) |
| `extension` vitest + build | 35 passed (+8 viewer); build succeeded |
| Live stack, trained model | Fake video, real video and a face image all produced 3 heat-map PNGs per explained face; images served as image/png, no-store, nosniff; bad kind/sequence/id -> 404; deleting an analysis removed its image folder and the URLs then returned 404; no artifacts left over |
| Real browser UI (uploaded a face through the popup) | Score, assessment, risk, confidence and the Original / Grad-CAM / Attention viewer rendered; all three images loaded; labels and legend correct |
| Explanation validity (trained model, real test faces) | Maps depend on learned weights (randomisation check passed). Grad-CAM weakly faithful (deletion test, small effect); attention rollout NOT faithful as importance (reversed ordering). Details in docs/EXPLAINABILITY.md |

Bug found and fixed: unknown URLs returned 500 instead of 404 (catch-all error handler); added NOT_FOUND error code. Not done: compare-slider UI, per-frame explanation for every frame (only the 3 most suspicious), PDF/video timeline UI (Phase 5), Chrome/Edge extension-context check of the new UI.

## Phase 5 verification (actual results, 2026-11-16)

| Check | Result |
|---|---|
| `ai-service` pytest (CUDA torch) | 84 passed |
| `backend-java` `mvn test` | 62 passed (duration stored and exposed) |
| `extension` vitest + build + tsc | 45 passed (+9: video timeline, page results); build succeeded |
| Live stack, real Celeb-DF test video | COMPLETED, MODEL, 16 of 298 frames sampled evenly over 9.93 s, all with timestamps; heat maps on the 3 most suspicious frames |
| Live stack, 14-page PDF with face photos on pages 2, 9, 12 | 10 of 14 pages analysed, skipped pages 4/7/10/13 reported, 3 pages with a face scored (with heat maps), 7 text-only pages "No face detected, not scored" |
| Real browser UI | Timeline (16 markers on the time axis, most suspicious enlarged, heat-map dots, legend, ranked list) and page list rendered; clicking a frame or page syncs the heat-map viewer |
| Aggregation comparison | No strategy beats the mean (overlapping bootstrap intervals); mean kept. See docs/EVALUATION.md |
| PDF rendering check | Accuracy 0.883 direct vs 0.867 via PDF on 60 faces; same 0.10 false-positive rate |

Not done: 16-frame evaluation (only 8-frame crops exist); real-world or scanned PDFs; checking the new timeline in Chrome itself (user step); keyboard-only walkthrough of the timeline in a real browser (markers are buttons with aria-labels and pass component tests).
Test hygiene: the browser-tab test used a temporary CORS variable set only in the launching shell (not `.env`) and was reverted; an extension-origin upload returned 201 afterwards.

## Phase 6 verification (actual results, 2026-11-16)

| Check | Result |
|---|---|
| `backend-java` `mvn test` | 90 passed (+28: PDF content, JSON fingerprint and tamper check, report service rules, endpoints, deletion) |
| `extension` vitest + tsc + build | 64 passed (+17: report panel, download helpers, history detail view and filters) |
| Live stack (real Celeb-DF test video) | Report before completion -> 409; after completion PDF 818 KB and JSON 11 KB generated in under a second, headers correct, `X-Report-Sha256` equals the body's hash; second request served from storage; bad format -> 400; DELETE report -> 204 and folder removed, analysis kept, second DELETE -> 404; deleting the analysis removes reports and artifacts |
| PDF rendered and inspected (4 pages) | Clear result, disclaimer, file/model/coverage tables, frame table, 3 heat-map rows with method labels, limitations and measured-performance note, fingerprint |
| Independent verification (`scripts/verify_report.py`) | Untouched report MATCH; one edited value MISMATCH |

Bugs found by checking the real output (not by unit tests): the PDF claimed its fingerprint equalled the JSON's but the two were generated separately and differed (fixed: both are rendered from one stored document, covered by a test and re-verified live); the "Limitations" heading was stranded at a page bottom (fixed, test added). Also found while writing tests: the report lacked the "not proof of authenticity" line that the UI shows for a clean result (added).

Chrome check: the user confirmed in Chrome that the Forensic report panel works (both reports downloaded and listed with their file hashes).

Not done: report text in other languages; a digital signature (the fingerprint is tamper evidence only); a "history enabled/disabled" preference (PRD UserPreference).

## Phase 7 log (started 2026-11-16)

Deadline: next month (user). Order: (1) right-click image analysis, (2) security checks, (3) end-to-end smoke test, (4) setup guide verified from a clean copy, (5) performance benchmarks after training frees the GPU, (6) Chrome/Edge checklist and demo script.

**1. Right-click "Analyse with TruthLens" (done, automated tests only)**: manifest v3 background service worker, `contextMenus` permission, per-site optional host permission requested at click time, image fetched in the browser (no cookies/referrer, type and size checked), handed to the popup through IndexedDB (bytes, 10 min expiry, deleted when taken), popup pre-selects the file and still requires consent + Analyse. Extension tests 93 passed (+29: image fetching and every rejection path, menu handler incl. permission denial / popup-open fallback / storage failure, hand-off store, popup behaviour); build emits `background.js` (2.9 KB, no eval, no DOM use). **Not yet tried in a real browser**: loading the extension in Chrome and Edge and right-clicking a real image is a user step (see docs/COMPATIBILITY.md when written).

**2. Security hardening (done)**: docs/SECURITY.md. Probe 42/42 and static scan 23/23 on the live stack. Dependency audit 273 -> 30 known findings after upgrades (Spring Boot 3.5.16 + patched Tomcat/Jackson/PostgreSQL/Spring/Log4j; FastAPI 0.163 / Starlette 1.10 / Pillow 13 / PyMuPDF 2.1; Vite 6.4 / Vitest 3.2). A test caught PyMuPDF 2.x leaving a file handle open after rejecting a bad PDF; the PDF is now opened from memory. Remaining: 2 unused Spring features, 23 in PyTorch 2.5.1 (left on purpose: the model was trained and calibrated on it), 5 in the Vitest test runner. After the upgrades: Java 97, AI service 87, extension 93 tests pass.

**3. End-to-end smoke test (done)**: `scripts/smoke_test.py` against the live stack: 13/13 checks with the synthetic image, 40/40 with a real face crop, an RTFS fake clip and a PDF (upload, poll, real model in use, JSON + PDF report, fingerprint verifies, history, delete, gone).

**4. Setup guide (verified from a clean copy on the same machine, 2026-11-17)**: docs/SETUP.md, `scripts/dev-stop.ps1`, `.env.example` now documents `AI_MODEL_DIR`/`AI_DEVICE`. Restart cycle of stop/start was exercised on this machine; a clean copy was set up from SETUP.md and passed the smoke test (13/13 and 40/40), probe (42/42) and 97 Java tests; one hazard found and documented (copying must not drop `ai-service/app/models`). Still not tested: another physical machine and a from-scratch database.

**5. Performance (done)**: docs/PERFORMANCE.md (`scripts/benchmark.py`): image 0.54 s, 16-frame video 5.8 s, 3-page PDF 1.3 s median on the GTX 1650 laptop; one sample per type, largest inputs not timed.

**6. Compatibility and demo (written)**: docs/COMPATIBILITY.md (Chrome verified by the owner for the main flows; **Edge not tested, checklist provided**), docs/DEMO.md. Model v2 (Celeb-DF + RTFS) is the live model since 2026-11-17 (docs/EVALUATION.md).

**7. Phase 6/7 leftovers (2026-11-17)**: (a) **History on/off preference (PRD UserPreference)**: a switch in the popup (default on, kept in the browser only). When off, a result made while it is off is deleted from the service as soon as the user leaves it ("Analyse another file"), is never listed in History, and anything left behind by a closed popup is deleted the next time the popup opens; older analyses are unaffected and the popup says so. 5 new component tests (extension 98 passed). (b) **Browser end-to-end test**: `extension/e2e/e2e.mjs` (`npm run e2e`) loads the built extension into the installed Microsoft Edge 157 with Playwright and drives the real popup against the live stack: 17/17 checks passed (see docs/COMPATIBILITY.md; this is also the first Edge evidence). Playwright's own Chromium build would not start on this laptop (side-by-side configuration error), so the installed Edge is used. Not automatable: the native right-click menu and the per-site permission prompt. (c) **Clean-copy setup check**: see item 4. Not built (no decision to build them): report digital signature, report translations.

**8. DeepSpeak preparation (2026-11-17; waiting for access)**: docs/DEEPSPEAK.md. Scripts written and tested on synthetic data only: `training/deepspeak.py` (manifest with whole generators held out and identity-disjoint splits), `training/deepspeak_eval.py` (per-generator evaluation of any models), `scripts/deepspeak_download.py` (lists the repo; reads single videos out of the remote zips; refuses without `--confirm` or above a size cap), `scripts/deepspeak_pipeline.py` (manifest -> download -> extract -> merge -> train v3 -> evaluate vs v2). 10 new tests (AI service 97). The public listing showed 25 zips of about 5 GB (133.7 GB) plus 3 annotation CSVs, so a subset must come out of the zips. **No DeepSpeak data downloaded, no DeepSpeak result exists.**

**9. FaceForensics++ run (2026-11-22)**: access granted; 250 c23 videos per set (original, Deepfakes, Face2Face, FaceSwap, NeuralTextures, FaceShifter) being downloaded with the official script (docs/FACEFORENSICS.md). `training/faceforensics.py` (official splits, NeuralTextures and FaceShifter held out for test) and `scripts/faceforensics_pipeline.py` written; manifest test added (AI service tests 98). **Result (2026-11-23): v3 does not beat v2; v2 stays live** (docs/EVALUATION.md, docs/FACEFORENSICS.md).

## Stress test result (2026-11-16)
Option 3 done: 96 real + 96 modern face-swap videos (RTFS-10K subset, 494 MB, CC BY-SA 4.0, downloaded with the user's approval into `datasets/stress-rtfs/`).
The trained model flags 0/96 fakes as Manipulated-like (AUC 0.721 [0.651, 0.794] vs 0.973 on Celeb-DF). Details and caveats in docs/EVALUATION.md.
Consequence: the in-dataset result is real but narrow; improving generalisation (option 2) is now the main research task. The RTFS data used here must stay held out
if RTFS is later used for training (split by target clip, keep these 96).

## Incident log
- 2026-11-16 (model limitation, not a bug): a user-supplied high-quality deepfake (screen recording of a social-media short) was scored Real-like / 86. Diagnosed: faces detected and cropped correctly; compression robustness test shows recall stays 0.88-0.91 under JPEG q40 and down-scaling, so the miss is most likely domain shift to an unseen deepfake pipeline. Recorded in docs/EVALUATION.md as a known failure case. No code changed.
- 2026-11-16: user saw "The request failed" on every upload. Cause: a `CORS_ALLOWED_ORIGINS=http://localhost:4173` line I had added to the dev `.env` for a browser-tab test and not removed; with CORS configured the backend answered the extension's origin with `403 Invalid CORS request` (plain text). Fixed by removing the setting; the extension now explains a non-JSON 403; the popup footer no longer claims no model exists; README documents that the setting must include the extension origin if used. Extension tests 36 passed.

## Decision log
- 2026-11-16: **UI wording (option 1 after the failure case).** `REAL_LIKE` is displayed as "No manipulation detected" (API value unchanged) and every scored MODEL result carries a note: trained only on Celeb-DF face swaps, can miss newer/higher-quality/differently made deepfakes, other manipulation types are out of scope; a clean result additionally says it is not proof of authenticity. PRD updated to v1.2 (v1.1 kept as `TruthLens_PRD_v1.1_before_wording_change.docx`). Extension tests 47 passed.
- Order agreed with the user for improving generalisation: (1) wording [done], (3) stress-test set of unseen deepfakes, (2) retrain with more data after FaceForensics++ access.
- 2026-11-14: **Docker dropped** (laptop cannot run it reliably). Dockerfiles and docker-compose removed; PRD updated to v1.1 (original kept as `TruthLens_PRD_v1.0_original.docx`); Testcontainers replaced by a local PostgreSQL test database; PostgreSQL to be installed natively in Phase 1.

## Known gaps / next
- Phase 2 decisions: OpenCV for video (no FFmpeg install); mock is opt-in (`AI_INFERENCE_MODE=mock`), default `none`; `inference_mode` persisted per job so mock values are never mistaken for real; media deleted right after processing; context menu still deferred.
- Phase 1 decisions: Flyway for schema; per-type upload limits (image 20 MB, video 100 MB, PDF 50 MB, 50 MP); 24 h retention; consent required on every upload.
- Maven is not on PATH; a temporary copy was used. Install Maven 3.9+ or add a Maven wrapper in Phase 1.
- Phase 1: freeze upload limits, DB schema approach (Flyway vs ddl-auto), define `analysis.*.json` contracts, background worker + context menu.

