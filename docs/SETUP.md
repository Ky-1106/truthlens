# Setup guide (Windows, native, no Docker)

Tested on Windows 11, AMD Ryzen 7 3750H, 8 GB RAM class laptop with an NVIDIA GTX 1650 (4 GB). A GPU is optional: set `AI_DEVICE=cpu` to run without one (slower).

> **Verified from a clean copy (2026-11-17).** A copy of the repository without `.env`, `.venv`, `node_modules`, build output or model weights was set up by following this guide on the same machine, with the CPU PyTorch wheel and `AI_DEVICE=cpu`: venv and pip installs, `npm install` + `npm run build`, `mvn test` (97 passed), `scripts\dev-start.ps1`, then `scripts\smoke_test.py` (13/13 with the synthetic image, 40/40 with a real image, video and PDF) and `scripts\security_probe.py` (42/42). Not covered: a second physical machine, a database created from scratch (the clean copy reused the existing local database), and the GPU wheel (documented from the original install).
>
> **Copying the project:** the folder `ai-service\app\models` is *source code*; the trained weights are in `ai-service\models_v2` (not in the repository). Do not exclude every folder called `models` when copying, or the AI service will fail with `No module named 'app.models'`.

## 1. Install the tools

| Tool | Version | Check |
|---|---|---|
| JDK | 21 or newer | `java -version` |
| Maven | 3.9+ | `mvn -version` |
| Python | 3.11 (`py -3.11`) | `py -3.11 --version` |
| Node.js | 20+ | `node -v` |
| PostgreSQL | 17 (native) | `psql --version` |
| Chrome or Edge | current | |

## 2. Database (once)

```powershell
& "C:\Program Files\PostgreSQL\17\bin\psql.exe" -U postgres -v pw="CHOOSE_A_PASSWORD" -f scripts\db-setup.sql
```

Flyway creates the tables the first time the backend starts.

## 3. Configuration

Copy `.env.example` to `.env` (git-ignored) and set:

* `DB_PASSWORD` to the password you chose above.
* `BACKEND_PORT` (use 8081 if 8080 is busy).
* `AI_INFERENCE_MODE=model` and `AI_MODEL_DIR` to the folder that contains `hybrid_best.pt` and `calibration.json` (use an absolute path). The weights are not in the repository (`*.pt` is git-ignored): copy `ai-service/models_v2/` from the machine where training was done.
* `AI_DEVICE=cpu` if the machine has no NVIDIA GPU.

With `AI_INFERENCE_MODE=mock` the stack runs without model files, but every result is labelled MOCK and is not a detection.

## 4. AI service environment (once)

```powershell
cd ai-service
py -3.11 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
# GPU (GTX 1650, CUDA 12.1 wheels):
.venv\Scripts\python.exe -m pip install torch==2.5.1 torchvision==0.20.1 --index-url https://download.pytorch.org/whl/cu121
# or CPU only:  ... --index-url https://download.pytorch.org/whl/cpu
.venv\Scripts\python.exe -m pip install -r requirements-ml.txt
```

`timm` fetches the pretrained EfficientNet and ViT backbones from the Hugging Face hub the first time the model loads (needs internet once; the weights are then cached). The fine-tuned weights come from `AI_MODEL_DIR`.

## 5. Start and stop

```powershell
powershell -ExecutionPolicy Bypass -File scripts\dev-start.ps1     # AI service :8000, backend :BACKEND_PORT
powershell -ExecutionPolicy Bypass -File scripts\dev-stop.ps1
```

The backend needs about 30 seconds to start. Check it: `http://localhost:8081/api/v1/health` should show `"status":"UP"` and `"modelLoaded":true`.

## 6. Build and load the extension

```powershell
cd extension
# only if the backend is not on 8080:
"VITE_API_BASE_URL=http://localhost:8081" | Out-File -Encoding ascii .env.local
npm install
npm run build
```

Chrome: `chrome://extensions`, enable Developer mode, **Load unpacked**, choose `extension\dist`. Edge: `edge://extensions`, same steps. After rebuilding, press the reload icon on the extension card.

## 7. Verify the installation

```powershell
python scripts\smoke_test.py                       # synthetic image, 13 checks
python scripts\smoke_test.py --image face.png --video clip.mp4 --pdf doc.pdf   # real samples
python scripts\security_probe.py                   # 42 abuse-case checks (needs the stack running)
python scripts\security_scan.py                    # 23 static checks
```

Browser end-to-end test (needs the stack running, the extension built, and Microsoft Edge installed; it loads `extension\dist` into Edge and drives the real popup):

```powershell
cd extension
npm install        # installs Playwright (it drives the installed Edge, no extra browser download is needed)
npm run build
npm run e2e        # 17 checks; add --headed to watch, --image <face.png> to use another image; E2E_CHANNEL=chrome is not supported by current Chrome
```

Unit and integration tests (they do not need the stack running):

```powershell
cd backend-java; mvn test                          # 97 tests
cd ai-service;   $env:AI_INFERENCE_MODE="mock"; .venv\Scripts\python.exe -m pytest      # 87 tests
cd extension;    npm test                          # 98 tests
```

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| Popup shows backend DOWN | Backend not started, or the port in the extension build does not match `BACKEND_PORT`. |
| Health says `DEGRADED`, AI service DOWN | The AI service is still loading the model (up to about 40 s) or crashed; read the console window it opened. |
| `MODEL_NOT_AVAILABLE` on every upload | `AI_INFERENCE_MODE` is `none`, or `AI_MODEL_DIR` is wrong. |
| Backend fails with a Flyway or password error | `DB_PASSWORD` in `.env` differs from the one given to `db-setup.sql`. |
| Port 8080 is taken | Set `BACKEND_PORT=8081`, rebuild the extension with `VITE_API_BASE_URL`, reload it. |
| Model load error about `torch.load` or `weights_only` | The checkpoint was not produced by this project's training code; only use its own checkpoints. |
| 429 `RATE_LIMITED` | More than 30 uploads per minute from one address; wait a minute or raise `UPLOADS_PER_MINUTE`. |
