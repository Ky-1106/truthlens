# TruthLens — Architecture and Implementation Plan

Source of truth: `TruthLens_PRD.docx` (v1.0). V1 scope: **images, videos, PDFs**. GIF is out of scope (no code, no UI).

## 1. Architecture

```
Chrome / Edge  (MV3, React + TS + Vite + Tailwind)
   popup · side panel · context menu · results · report
        │  HTTPS / REST (multipart upload, JSON)
        ▼
Java 21 / Spring Boot 3  — public API (:8080)
   validation · jobs · history · report metadata · retention/deletion
        │  HTTP REST, private network, shared-token auth
        ▼
Python 3.11 / FastAPI — AI service (:8000, never public)
   decode · frames/pages · preprocess · EfficientNet-B0 + ViT-B/16 → fusion → head
   Grad-CAM · attention rollout · calibration · aggregation
        
PostgreSQL (native install, metadata only)   +   temporary media/artifact dir (OS temp, auto-deleted)
```

**How they communicate**
- Extension → Java: `POST /api/v1/analyses` (multipart), poll `GET /api/v1/analyses/{id}`, `GET …/report`, `DELETE …/{id}`. The extension holds no secrets or weights.
- Java → Python: `POST /internal/v1/inference` (multipart). Requests carry `X-Internal-Token` (env var). Python returns scores, per-frame/page details and explanation images; Java persists metadata only.
- Jobs are asynchronous (`QUEUED → PROCESSING → COMPLETED | FAILED`), so video/PDF never block a request.
- Inference results carry `inferenceMode: MOCK | MODEL`; the UI labels MOCK loudly.

## 2. Decisions made (and decisions still open)

| Decision | Choice |
|---|---|
| Extension build | Plain Vite multi-entry build (no CRXJS) — fewer dependencies. Background worker entry added in Phase 1. |
| Styling | Tailwind CSS 3.4 (pinned; v4 changes the toolchain). |
| Java HTTP client | Spring `RestClient` (no extra dependency). |
| Java → Python auth | Shared token header, from Phase 2. Spring Security only if/when accounts are added (PRD: out of V1). |
| DB schema | Flyway is **not** added in Phase 0; decide in Phase 1 (Flyway vs `ddl-auto`). |
| ML dependencies | Kept out of Phase 0 so the service starts fast; torch/timm arrive in Phase 3. |
| Video decoding | OpenCV (bundled FFmpeg) decodes MP4/WEBM, so no FFmpeg binary is installed. `ffprobe` is not used. |
| Preprocessing (Phase 2, provisional) | Full-frame path only: RGB, aspect-preserving resize + 224 center crop, ImageNet normalisation. PDF pages are resized whole (no crop) so no page content is discarded. Face-crop vs full-frame is still open (PRD section 21, Phase 3). |
| Frozen limits (Phase 2) | Video: max 120 s, 16 uniformly sampled frames. PDF: 10 pages evenly spaced, 100 DPI (clamped to 25 MP per page). Image: 50 MP. Processing timeout 120 s, 2 concurrent jobs. All env-configurable. |
| Aggregation (baseline, PRD 7.4) | Mean truth score across analysed items, plus the lowest-score item marked as max-risk. Alternatives are compared during Phase 3/5 evaluation. |
| Job processing | Java runs jobs on a bounded executor (2 threads, queue 100). Atomic `QUEUED -> PROCESSING` claim, media deleted after each job, interrupted jobs failed on restart, queued jobs re-submitted. |
| Reports (Phase 6) | OpenPDF 1.3.43 for PDFs (small, no native dependencies). The JSON report is the stored source of truth and the PDF is rendered from the same document, so both share one SHA-256 fingerprint. Stored in temporary storage with the analysis; see docs/REPORTS.md. |
| Explainability (Phase 4) | Grad-CAM implemented directly (no pytorch-grad-cam, to avoid an opencv-python clash); attention rollout via hooks on timm's attention dropout with fused attention temporarily off. Heat maps for the 3 most suspicious scored faces, as PNGs in temporary storage, deleted with the analysis. See docs/EXPLAINABILITY.md. |
| Media storage | Temp directory under the OS temp path (`AI_TEMP_DIR`), random IDs, deleted after job; no raw media in PostgreSQL. |
| Deployment | **No Docker** (laptop cannot run it reliably). Native run scripts in `scripts/`; PostgreSQL installed natively. PRD updated to v1.1. Testcontainers is replaced by tests against a local PostgreSQL test database. |

**Open (PRD §21, to freeze before Phase 3):** ViT checkpoint (`vit_base_patch16_224`, timm), face detector, face-crop vs full-frame vs both, upload/duration/frame/page/DPI limits, calibration method (temperature scaling proposed) and risk-band thresholds, retention window.

## 3. Folder structure

```
truthlens/
├── extension/            Vite + React + TS + Tailwind, MV3
│   ├── public/manifest.json
│   └── src/{background,content,popup,sidepanel,components,services,styles}
├── backend-java/         Spring Boot 3.3 / Java 21 / Maven
│   └── src/main/java/com/truthlens/{api,config,...}
├── ai-service/           FastAPI
│   ├── app/{api,media,models,explainability,inference}
│   ├── training/         dataset prep, training, evaluation scripts (Phase 3)
│   └── tests/
├── shared/api-contracts/ JSON examples, error codes
├── scripts/              native run scripts (dev-start.ps1)
├── docs/                 ARCHITECTURE.md, PROGRESS.md
├── .env.example  .gitignore  README.md
```

## 4. Dependencies

- **Extension:** react 18, react-dom, vite 5, @vitejs/plugin-react, typescript 5, tailwindcss 3.4, postcss, autoprefixer, vitest, @testing-library/react, jsdom, @types/chrome.
- **Backend:** spring-boot-starter-{web,validation,data-jpa}, postgresql driver, spring-boot-starter-test. Later: a PDF-report library (OpenPDF or similar — decide in Phase 6).
- **AI service now:** fastapi, uvicorn, pytest, httpx. **Later:** python-multipart, opencv-python-headless, Pillow, PyMuPDF (Phase 2); torch, torchvision, timm, scikit-learn, pytorch-grad-cam (Phase 3–4); FFmpeg binary installed locally and on PATH (Phase 2).

## 5. Technical challenges and risks

1. **Compute.** Dev machine has a GTX 1650 (4 GB). Full ViT-B/16 fine-tuning will not fit; plan: frozen/partially-unfrozen ViT, small batches, mixed precision, cached features, and training on a free cloud GPU (Colab/Kaggle) if needed. Inference on CPU/GPU is fine.
2. **Dataset access.** Celeb-DF requires a request/licence; FF++ and DFDC need agreements. Can't start Phase 3 training until access is granted — apply early.
3. **Generalisation.** Celeb-DF-trained models degrade on other manipulation types. Report cross-dataset results honestly.
4. **Grad-CAM on a fused model.** Needs a defined target (the fused logit w.r.t. EfficientNet's last conv block); ViT attention rollout needs attention weights (timm fused attention must be disabled for extraction).
5. **Extension limits.** Cross-origin/DRM media often can't be fetched → clear error, local upload is the reliable path. MV3 service workers are short-lived — job state lives on the backend, not in the worker.
6. **Resource abuse.** Decompression bombs, huge PDFs, long videos: hard caps enforced in both Java (cheap checks) and Python (decode checks).
7. **Environment.** This machine has JDK 24 (project targets 21 via `--release 21`), Python 3.13 default (project uses 3.11 via `py -3.11`), and Maven is not on PATH (a temporary copy was used). Docker is not used because the laptop cannot run it reliably; port 8080 is occupied by another local `httpd`, so the backend runs on 8081 here.

## 6. Phased plan

| Phase | Scope | Done when |
|---|---|---|
| **0 Foundation** | Monorepo, native run scripts, env templates, health endpoints, README | All services start, health passes, tests pass |
| **1 Extension + Java** | Upload UI, validation, job lifecycle, PostgreSQL, API docs | Valid file → job id + status |
| **2 Python skeleton** | FastAPI media pipeline (image/video/PDF decode), Java↔Python, labelled MOCK | Java calls Python; UI shows MOCK banner |
| **3 Model** | EfficientNet-B0 + ViT-B/16 + fusion, training, calibration, checkpoints, real metrics | Image E2E returns real model output |
| **4 Explainability** | Grad-CAM, attention rollout, overlay UI | Image result shows both, labelled correctly |
| **5 Video + PDF** | Bounded sampling, frame/page inference, aggregation, timeline/page UI | Timestamped frames, page-level results |
| **6 Results + reports** | Score/risk bands, history, PDF + JSON report, deletion | Report downloads; delete purges artifacts |
| **7 Hardening** | Security, perf evaluation, Chrome/Edge testing, deployment | Acceptance tests pass, limits documented |

Each phase ends with: files changed, commands, real test output, remaining issues, README/PROGRESS update, then a stop for approval.
