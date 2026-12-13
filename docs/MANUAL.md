# TruthLens: manual for running the project

Step-by-step commands for running, testing and rebuilding TruthLens on Windows, written so that no assistant is needed. Commands are for **PowerShell**,
run from the repository root (`<repo>` below). The full set-up guide is `docs/SETUP.md`.

Contents: 1 What TruthLens is · 2 Run it every day · 4 Load the extension · 5 Read a result · 6 If something goes wrong ·
7 Change the code and test it · 8 Models and retraining · 9 The pasted-face check · 10 Fresh setup on another computer

---

## 1. What TruthLens is

A browser extension (Chrome or Edge) that checks images, videos and PDFs for face manipulation. It needs **two programs running on your computer** plus the database:

| Part | What it is | Port |
|---|---|---|
| PostgreSQL | the database (runs as a Windows service, normally always on) | 5432 |
| AI service | Python program that holds the trained model | 8000 |
| Backend | Java program the extension talks to | **8081** |
| Extension | the browser popup, loaded from `extension\dist` | - |

Everything stays on your computer. **If the extension says "backend unreachable", the two programs are not running. Start them (section 2).**
(If something else on your computer uses port 8080, that is not TruthLens; leave it alone.)

Main folder: `<repo>`. Open PowerShell and go there first:

```powershell
cd <repo>
```

---

## 2. Run it every day

### Start

1. Make sure the database is running (almost always true):
   ```powershell
   Get-Service postgresql-x64-17
   ```
   It must say `Running`. If it says `Stopped`, open PowerShell **as Administrator** and run `Start-Service postgresql-x64-17`.
2. Start TruthLens:
   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\demo-start.ps1
   ```
   Two console windows open (AI service and backend). **Do not close them**; closing them stops TruthLens.
3. Wait about a minute, then check:
   ```powershell
   curl.exe -s http://localhost:8081/api/v1/health
   ```
   You want `"status":"UP"` and `"modelLoaded":true`. (You can also paste `http://localhost:8081/api/v1/health` into a browser.) If it is not up yet, wait 30 seconds and repeat.
4. Open the extension in Chrome or Edge (section 4) and use it.

### Stop

```powershell
powershell -ExecutionPolicy Bypass -File scripts\dev-stop.ps1
```

### Quick self-test (about 1 minute)

```powershell
ai-service\.venv\Scripts\python.exe scripts\smoke_test.py --image <a-face-photo.jpg>
```
It uploads the picture, waits for the result, downloads both reports, then deletes everything. Last line should be `14/14 checks passed` (13 checks when run with no files, 27 with an image and a video).

> `demo-start.ps1` starts the already-built Java code and does **not** need Maven. `dev-start.ps1` is the older start script; it needs Maven, which has been removed from this laptop (see section 10 to reinstall it).

---

## 4. Load the extension in the browser

Chrome: type `chrome://extensions` in the address bar. Edge: `edge://extensions`.

1. Turn on **Developer mode**.
2. Click **Load unpacked** and choose `<repo>\extension\dist`.
3. Click the puzzle-piece icon and pin **TruthLens**.

After any rebuild of the extension (section 7) press the **reload** arrow on the extension card.

How to use: click the icon, choose a file, tick the consent box, press **Analyse media**. To check a picture on a web page, right-click it and choose **Analyse with TruthLens** (the browser asks you to allow that site once).
The popup shows the status of the backend, AI service and model at the bottom: all three must be green.

---

## 5. How to read a result

| You see | Meaning |
|---|---|
| **AI authenticity score** 0-100 | High = looks real, low = looks manipulated. It is an indication, never proof. |
| **No manipulation detected** | The model found none of the artefacts it was trained on. It does **not** prove the file is real. |
| **Manipulated-like** | The model found signs of a face swap. |
| **Inconclusive** | In between, or nothing could be scored (no face found). |
| **Possible pasted face** (red box) | The new check found that the face and neck do not match, which can happen when one face is pasted onto another head. Open the **Neck/jaw** view to see where. If it raises the verdict, the card says so. |
| **Original / Grad-CAM / Attention / Neck/jaw** views | Heat maps. Warm colours mean "look here". They explain the model; they are not proof. Grad-CAM and Attention are different methods and may disagree. |
| Forensic report (PDF or JSON) | A downloadable record of the result with a fingerprint. `python scripts\verify_report.py <file.json>` re-checks the fingerprint. |
| **MOCK** label | Placeholder values for testing. Never a real result. Appears only if `AI_INFERENCE_MODE=mock`. |

Limits to always state: it checks faces only (no audio), it can miss new or high-quality fakes, it is not built for fully AI-generated pictures, and the pasted-face check needs the neck to be visible.

---

## 6. If something goes wrong

| Problem | What to do |
|---|---|
| Extension says **backend unreachable** / backend DOWN | The programs are not running (laptop restarted, windows closed, long sleep). Run `scripts\demo-start.ps1` (section 2) and wait a minute. |
| Health shows `DEGRADED` or the AI service DOWN | The AI service is still loading the model (up to about 60 s). Wait and check again. If it stays down, look at the AI service console window for the error. |
| `MODEL_NOT_AVAILABLE` on every upload | `.env` has `AI_INFERENCE_MODE` set wrong or `AI_MODEL_DIR` points to a missing folder. It must say `model` and `<repo>\ai-service\models_v2`. Restart afterwards. |
| Port already in use (8000 or 8081) | An old copy is still running: run `scripts\dev-stop.ps1`, then start again. Do not stop an unrelated program on 8080. |
| Backend console shows an error about the database / password | PostgreSQL is stopped (see step 1 of "Start"), or `DB_PASSWORD` in `.env` is wrong. |
| Backend console says `Missing library` or will not start after a Windows clean-up | The Java libraries in `%USERPROFILE%\.m2` were deleted. Reinstall Maven (section 10) and run `dev-start.ps1` once with internet to download them again. |
| Extension looks old after a change | Rebuild it (`npm run build` in `extension`) and press reload on its card. |
| Extension still says unreachable although health is `UP` | The extension was built for a different port. Check `extension\.env.local` says `http://localhost:8081`, rebuild, reload. |
| Result is slow | First request after a start is slower. A CPU-only run is several times slower. Close other programs. |
| `pytest` or `python` "not found" | Use the project's own Python: `ai-service\.venv\Scripts\python.exe` instead of `python`. |
| PowerShell refuses to run a script | Always start scripts with `powershell -ExecutionPolicy Bypass -File ...` as shown. |
| Upload rejected | Limits: images 20 MB, videos 100 MB (up to 120 s), PDFs 50 MB; JPEG, PNG, WebP, MP4, WebM, PDF. |
| Too many uploads | More than 30 per minute is blocked; wait a minute. |
| Anything strange | `dev-stop.ps1`, restart the computer, then start from section 2. |

Both console windows show live logs. Copy the last red lines if you need to ask someone for help.

---

## 7. Change the code and test it

Rules: never commit or share the file `.env` (it holds the database password). Run the tests after every change.

| Part | Where | After a change |
|---|---|---|
| AI service (Python) | `ai-service\app` | Restart (`dev-stop.ps1`, `demo-start.ps1`). No build step. |
| Backend (Java) | `backend-java\src` | Stop first, then rebuild with `scripts\java-test.ps1 -NoTests`, then start. |
| Extension (TypeScript) | `extension\src` | `cd extension; npm run build`, then reload the extension. |

Run all tests (stop TruthLens first for the Java one, because it rebuilds the Java code):

```powershell
# Java backend: compiles and runs the tests without Maven. Expect "tests found: 99, passed: 99, failed: 0".
powershell -ExecutionPolicy Bypass -File scripts\java-test.ps1

# AI service (about 2 minutes). Expect 110 passed.
cd ai-service
$env:AI_INFERENCE_MODE = "mock"
.venv\Scripts\python.exe -m pytest -q
cd ..

# Extension. Expect 104 passed.
cd extension
npm test
cd ..
```

With TruthLens running and the extension built, the real-browser test (opens Microsoft Edge invisibly, expect `17/17 checks passed`):

```powershell
cd extension
npm run e2e
cd ..
```

Other checks (TruthLens running): `ai-service\.venv\Scripts\python.exe scripts\security_probe.py` (42 abuse-case checks) and `... scripts\security_scan.py` (static checks).

Documents that explain each part: `docs\ARCHITECTURE.md`, `docs\SETUP.md`, `docs\SECURITY.md`, `docs\REPORTS.md`, `docs\EXPLAINABILITY.md`, `docs\PERFORMANCE.md`, `docs\COMPATIBILITY.md`, `docs\PROGRESS.md` (history of what was done).

---

## 8. Models and retraining

| Folder in `ai-service` | What it is | Status |
|---|---|---|
| `models_v2` | trained on Celeb-DF + RTFS-10K, 11 epochs | **LIVE** (set in `.env`). Celeb-DF AUC 0.957, RTFS-10K AUC 0.989, stress set 82/96 fakes flagged, 3/96 real flagged |
| `models` | v1, trained on Celeb-DF only | kept as the baseline in the paper |
| `models_v3_ffpp` | with FaceForensics++ added | tried, not adopted |
| `models_v4_sbi` | with self-blended images added | tried, not adopted (worse on Celeb-DF) |

To switch the live model: edit `AI_MODEL_DIR` in `<repo>\.env`, then restart. The folder must contain `hybrid_best.pt` and `calibration.json`. All figures are in `docs\EVALUATION.md`.

The datasets are **outside** the repository in `<datasets>` (Celeb-DF v2, `stress-rtfs`, `faceforensics`, `pasted`). They have licences: do not upload or share them. Model weights (`*.pt`) are also not in the repository or on GitHub; keep a backup copy of `models_v2`.

To retrain (each is resumable; needs the GPU; plug in, and expect hours). Run from `<repo>`:

```powershell
ai-service\.venv\Scripts\python.exe scripts\option2_pipeline.py        # v2 (Celeb-DF + RTFS-10K), about 3 hours
ai-service\.venv\Scripts\python.exe scripts\sbi_pipeline.py            # self-blended-images experiment, about 2.5 hours
ai-service\.venv\Scripts\python.exe scripts\faceforensics_pipeline.py  # FaceForensics++ experiment, about 3 hours
```
Progress is written to a log file next to each dataset (for example `datasets\stress-rtfs\option2.log`). The detailed training notes are in `docs\TRAINING.md`.

---

## 9. The pasted-face check

* What it does: compares the face skin with the neck skin and the jaw outline, flags a mismatch, draws the **Neck/jaw** heat map, and never leaves a flagged file at "No manipulation detected". It is rule-based measurement plus a small fitted model, not a retrained network.
* Code: `ai-service\app\forensics` (`seam.py`, `paste.py`, `seam_model.json`). Measured results and limits: `docs\PASTED_FACE.md`.
* Switch it off (for example to reproduce the older results exactly): add the line `AI_SEAM_ANALYSIS=0` to `.env` and restart.
* Re-run its evaluation (test images are in `datasets\pasted`):
  ```powershell
  cd ai-service
  $env:PYTHONIOENCODING = "utf-8"
  .venv\Scripts\python.exe -m training.paste_eval eval        # detection rates per paste type and heat-map location
  .venv\Scripts\python.exe -m training.paste_eval endtoend    # final verdicts per image type (slow)
  cd ..
  ```
* **The learned detector (PasteNet)** adds a second check for realistic pastes: code in `ai-service\app\forensics\paste_net.py` and `ai-service\training\paste_net.py`, weights in `ai-service\models_paste` (not in the repository, back them up with `models_v2`).
  Without that folder the app still works and uses the rule-based check only. To rebuild it: `ai-service\.venv\Scripts\python.exe -m training.paste_net pool`, then `train`, `threshold` and `eval` (the frame pool and the test images need `datasets\pasted`; about 1.5 hours; results are written to `datasets\pasted\paste_net_report.json`). Details and limits are in `docs\PASTED_FACE.md`.

---

## 10. Fresh setup on another laptop

Install: JDK 21 or newer, Python 3.11, Node.js 20+, PostgreSQL 17, Maven 3.9+, Chrome or Edge. Copy the whole `truthlens` folder, including `ai-service\models_v2` (the weights are not on GitHub).

1. **Database (once).** In PowerShell, replace `CHOOSE_A_PASSWORD`:
   ```powershell
   & "C:\Program Files\PostgreSQL\17\bin\psql.exe" -U postgres -v pw="CHOOSE_A_PASSWORD" -f scripts\db-setup.sql
   ```
   It asks for the PostgreSQL administrator password you set when installing PostgreSQL.
2. **Settings.** Copy `.env.example` to `.env` and set `DB_PASSWORD` (same as above), `BACKEND_PORT=8081`, `AI_INFERENCE_MODE=model`, and `AI_MODEL_DIR` to the full path of `ai-service\models_v2`. No NVIDIA GPU? Add `AI_DEVICE=cpu`.
3. **AI service libraries (once, needs internet).**
   ```powershell
   cd ai-service
   py -3.11 -m venv .venv
   .venv\Scripts\python.exe -m pip install -r requirements.txt
   .venv\Scripts\python.exe -m pip install torch==2.5.1 torchvision==0.20.1 --index-url https://download.pytorch.org/whl/cu121
   .venv\Scripts\python.exe -m pip install -r requirements-ml.txt
   cd ..
   ```
   (For a laptop without an NVIDIA GPU use `https://download.pytorch.org/whl/cpu` instead of `cu121`.) The first model load downloads the EfficientNet and ViT backbones once from the internet.
4. **Maven** (needed to build the Java code the first time): download `apache-maven-3.9.9-bin.zip` from https://maven.apache.org/download.cgi, unzip it, then in PowerShell set `$env:MVN = "C:\path\to\apache-maven-3.9.9\bin\mvn.cmd"` and run `powershell -ExecutionPolicy Bypass -File scripts\dev-start.ps1` (it builds and starts everything). After the first successful run, `demo-start.ps1` is enough.
5. **Extension.**
   ```powershell
   cd extension
   "VITE_API_BASE_URL=http://localhost:8081" | Out-File -Encoding ascii .env.local
   npm install
   npm run build
   cd ..
   ```
   Then load `extension\dist` (section 4).
6. Run the self-test (section 2). The complete tested walkthrough, including a clean-copy check, is in `docs\SETUP.md`.
