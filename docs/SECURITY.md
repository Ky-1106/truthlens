# TruthLens security review (Phase 7)

Scope: the Chrome/Edge extension, the Java backend and the Python AI service, deployed **locally only** (localhost, no Docker).
Everything below was measured on 2026-11-16; re-run the three scripts to reproduce.

## How it was checked

| Tool | What it does | Result |
|---|---|---|
| `scripts/security_probe.py` | Sends hostile requests to the live backend (bad IDs, oversize and spoofed uploads, path traversal, malformed JSON, flooding, concurrent load) and cleans up after itself | **42 / 42 checks pass** |
| `scripts/security_scan.py` | Static checks of the repository (secrets, `.gitignore`, manifest permissions, dangerous JS patterns, CORS, bind addresses, file names in logs) | **23 / 23 checks pass** |
| `scripts/dependency_audit.py` | Looks up the exact installed versions of every npm, PyPI and Maven dependency in the public OSV database | See below |

Java unit/integration tests: 97 pass. Extension tests: 93 pass.

## Controls in place

* **Extension**: manifest permission is only `contextMenus`; fixed host access is the two local backend addresses; all other sites are optional permissions the user grants per site. No content scripts, no `eval`/`innerHTML`, strict content security policy. Uploads happen only after explicit consent.
* **Backend**: upload size/type validation by content sniffing (not file name), per-IP rate limit (HTTP 429 `RATE_LIMITED`), security headers on every response, structured error codes with no stack traces or messages, no wildcard CORS, no file names in logs, temporary artifacts deleted with their analysis.
* **AI service**: reachable only with a shared token (constant-time comparison), bound to localhost, no file names logged, model loaded with `weights_only=True`.
* **Secrets**: `.env` is git-ignored, the real database password appears nowhere else in the tree, `.env.example` holds placeholders only.

## Dependency audit

| Ecosystem | Before upgrades | Now |
|---|---|---|
| Maven (backend) | 88 | **2** |
| npm (extension) | 29 | **7** (test runner 5; picomatch 2, no fixed version published yet) |
| PyPI (AI service) | 156 | **23** (all in PyTorch 2.5.1) |
| **Total** | 273 | **32** |

All upgrades were re-tested: 97 Java tests, 93 extension tests plus a production build, 87 AI-service tests, and the 42/42 probe on the live stack.

Maven: upgraded Spring Boot 3.3.5 to 3.5.16 and pinned patched Tomcat 10.1.62, PostgreSQL driver 42.7.14, Jackson 2.22.4, Spring Framework 6.2.19 and Log4j 2.25.5. The two remaining findings are in `spring-webmvc` 6.2.19:

* GHSA-j9f9-w8pj-32f8 (Server-Sent Events fragment rendering): the backend uses no SSE.
* GHSA-pc63-qcmh-9cmg (`XsltView` path limitation): the backend uses no XSLT views.

Both concern features that are never enabled, so they are not reachable.

PyPI: upgraded FastAPI 0.115.5 to 0.163.1 (Starlette 1.10), Uvicorn, python-multipart, Pillow 11 to 13 and PyMuPDF 1.24 to 2.1. PyMuPDF 2.x kept a file handle open after rejecting a malformed PDF, which a test caught; the PDF is now opened from memory. The 23 remaining findings are all in PyTorch 2.5.1. Most concern loading untrusted checkpoints or unused operators (LSTM cells, `torch.jit`, quantisation). The service only loads its own checkpoints. Upgrading PyTorch was not done: the model was trained and calibrated on this version, and a change could silently shift results on a GTX 1650 machine. Treat it as a post-submission task.

npm: upgraded Vite 5.4 to 6.4.6, Vitest 2.1 to 3.2.7 and PostCSS. Five findings are in Vitest and its worker pool and need Vitest 4 or later. Two are a ReDoS in `picomatch` (GHSA-fc5q-39xc-vjpf, glob matching used by build and test tooling; OSV lists every published version up to 4.0.7, the newest, as affected, so there is nothing to upgrade to yet). Adding Playwright for the end-to-end test (a dev dependency that is never bundled) refreshed the lock file, which is when the `picomatch` entries appeared. All seven affect only commands run on the developer machine and never ship in the extension bundle.

## Residual risks and honest limits

* Local single-user deployment. There is no authentication, user accounts or TLS, because nothing is exposed beyond localhost. Exposing the services to a network would require adding all three.
* The rate limiter is per IP and in memory; it resets when the backend restarts.
* Analysis results are indicative, not legal proof (see `docs/REPORTS.md` and `docs/EVALUATION.md`).
* The dependency audit depends on the OSV database at the moment it is run; new advisories appear over time.
