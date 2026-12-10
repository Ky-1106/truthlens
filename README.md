# TruthLens

> **Running it yourself.** This is a university final-year project. The extension needs the backend and AI service running on your own computer ([docs/SETUP.md](docs/SETUP.md)). **Trained model weights and datasets are not included** (the datasets' terms do not allow redistribution), so without training your own model you can run the system with `AI_INFERENCE_MODE=mock`, whose results are placeholders labelled MOCK and are not detections. Results from any model here are indicative only and are not forensic or legal proof.

AI-assisted multimedia authenticity assessment as a Chrome/Edge extension (images, videos, PDFs).
Hybrid EfficientNet-B0 + ViT-B/16 model with Grad-CAM and attention-rollout explanations.

> **Status: Phase 7 (testing and deployment), nearly complete.** A trained hybrid model (EfficientNet-B0 + ViT-B/16, trained on Celeb-DF v2 and RTFS-10K) scores images, videos and PDFs with Grad-CAM and attention-rollout explanations and downloadable forensic reports. It detects the face-swap styles it was trained on and is unreliable on unseen generators; results are indicative, not proof. Numbers and limits: docs/EVALUATION.md. Setup: docs/SETUP.md. Security: docs/SECURITY.md. Performance: docs/PERFORMANCE.md. Browser checks: docs/COMPATIBILITY.md. Demo plan: docs/DEMO.md.

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for design and plan, [docs/PROGRESS.md](docs/PROGRESS.md) for status.

## Modules

| Module | Stack | Port |
|---|---|---|
| `extension/` | React, TypeScript, Vite, Tailwind, MV3 | — |
| `backend-java/` | Java 21, Spring Boot 3.3, JPA, PostgreSQL | 8080 |
| `ai-service/` | Python 3.11, FastAPI | 8000 (private) |

## One-time database setup

```bash
& "C:\Program Files\PostgreSQL\17\bin\psql.exe" -U postgres -v pw="CHOOSE_A_PASSWORD" -f scripts\db-setup.sql
```

Then copy `.env.example` to `.env` and set `DB_PASSWORD` to the same value. Flyway creates the tables when the backend starts.

## Run natively (Docker is not used)

Requires JDK 21+, Maven 3.9+, Python 3.11, Node 20+. PostgreSQL 17 (native install) is required from Phase 1. Docker is intentionally not part of this project.

```bash
powershell -ExecutionPolicy Bypass -File scripts\dev-start.ps1
```

If port 8080 is busy (it was on the dev laptop), set `BACKEND_PORT=8081` before starting and put `VITE_API_BASE_URL=http://localhost:8081` in `extension/.env.local` before `npm run build`.

## Run modules individually

AI service (Python 3.11):

```bash
cd ai-service
py -3.11 -m venv .venv && .venv\Scripts\activate
pip install -r requirements-dev.txt
pytest
uvicorn app.main:app --port 8000
```

Backend (needs JDK 21+ and Maven 3.9+; PostgreSQL is not required for the Phase 0 tests):

```bash
cd backend-java
mvn test
mvn spring-boot:run
```

Extension:

```bash
cd extension
npm install
npm test
npm run build
```

Load in Chrome/Edge: open `chrome://extensions` (or `edge://extensions`), enable Developer mode, **Load unpacked**, choose `extension/dist`.

Popup preference **Keep analyses in History** (on by default): when switched off, new results are deleted from the service as soon as you leave them and are not listed in History. End-to-end browser test: `npm run e2e` (needs the stack running; see docs/SETUP.md).

## AI service modes

| `AI_INFERENCE_MODE` | Behaviour |
|---|---|
| `none` (default) | No model. Analysis jobs fail with `MODEL_NOT_AVAILABLE`. |
| `mock` | Deterministic placeholder values for testing service communication. Marked `inferenceMode: MOCK` in the API, with a MOCK banner in the extension. Not a detector. |
| `model` | The trained hybrid model from `AI_MODEL_DIR` (needs `hybrid_best.pt` and `calibration.json`, which are not in the repository). Marked `inferenceMode: MODEL`. |

Set it in `.env` (dev: `mock`). Media limits (video 120 s, 16 sampled frames, 10 PDF pages at 100 DPI, 50 MP images) are env-configurable; see `ai-service/app/config.py`. Video decoding uses OpenCV's bundled FFmpeg, so no separate FFmpeg install is needed.

## API

`POST /api/v1/analyses` (multipart `file` + `consent=true`), `GET /api/v1/analyses`, `GET /api/v1/analyses/{id}`, `DELETE /api/v1/analyses/{id}`, `GET /api/v1/health`. Full contract: [shared/api-contracts/openapi.yaml](shared/api-contracts/openapi.yaml). Errors use stable codes: [error-codes.json](shared/api-contracts/error-codes.json).

Uploads are validated by file signature (not name or client type): JPEG/PNG/WEBP, MP4/WEBM, PDF. Limits: image 20 MB, video 100 MB, PDF 50 MB, 50 megapixels. GIF is rejected (out of scope). Files are kept in a temporary directory (random names), never in the database, and are deleted as soon as processing finishes (or on request, or after 24 hours at the latest). Jobs run asynchronously: `QUEUED` -> `PROCESSING` -> `COMPLETED` or `FAILED`.

## Reports

Each completed analysis can be downloaded as a PDF or JSON forensic report (extension: result card -> "Download PDF report" / "Download JSON report"; past analyses via History -> View details). The JSON carries a SHA-256 fingerprint you can check with `python scripts/verify_report.py <file>`. Details, privacy and limits: [docs/REPORTS.md](docs/REPORTS.md).

## How to read a result

A "No manipulation detected" result means only that the model found none of the artefacts it was trained on (Celeb-DF v2 face swaps). It is **not** proof that media is authentic: newer, higher-quality or differently made deepfakes can be missed (see the documented failure case in docs/EVALUATION.md).

## Results views

Videos show a timeline of the sampled frames (position on the time axis, colour by calibrated class, the most suspicious frames ranked); PDFs show each analysed page with its result, the pages that were not analysed, and a note that only faces can be scored. Heat maps (docs/EXPLAINABILITY.md) follow the frame or page you select. Aggregation and its comparison: docs/EVALUATION.md.

## Backend CORS (optional)

The extension calls the backend through its `host_permissions`, so `CORS_ALLOWED_ORIGINS` should normally stay **empty**. If you set it, it must also contain the extension's own origin (`chrome-extension://<id>`, shown on the extensions page), otherwise the backend rejects every extension request with `403 Invalid CORS request`. Do not set it only to test the popup in a normal browser tab and forget to remove it.

## Extension permissions

| Permission | Why |
|---|---|
| `host_permissions: http://localhost:8080/*, http://localhost:8081/*` | Lets the popup call the local TruthLens backend (8081 is the fallback when 8080 is busy). A deployed backend URL is added here. |
| `permissions: contextMenus` | Adds "Analyse with TruthLens" to the right-click menu of images. Nothing else. |
| `optional_host_permissions: https://*/*, http://*/*` | **Not granted in advance.** When you right-click an image, the browser asks whether TruthLens may read images from that one site, so the extension can download that single image. You can decline, and you can revoke it later in the extension's site-access settings. |

Not requested: `activeTab`, `tabs`, `storage`, `downloads`, `<all_urls>`, content scripts or any background page scanning. Every analysis is started by you.

### Right-click image analysis
Right-click an image on a web page, choose **Analyse with TruthLens**, allow access to that site when asked. The extension downloads the image **in your browser** (no cookies, no referrer), checks its type (JPEG, PNG, WEBP) and size (20 MB), and opens the popup with the image selected. **Nothing is sent to TruthLens until you tick the consent box and press "Analyse media".** If the site blocks the download or you decline the permission, the popup explains why and you can save the image and upload it instead. Only http(s) and embedded (data:) images are supported; videos and other media are analysed through upload.

## Privacy

Media is never stored in PostgreSQL or committed. `.env`, model weights and datasets are git-ignored. Processing/retention policy is finalised in Phases 1 and 6.


## License

The source code is released under the [MIT License](LICENSE). The license does not cover the datasets or any model trained on them, which keep their own terms.
