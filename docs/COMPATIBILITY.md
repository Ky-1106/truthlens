# Browser compatibility (Chrome and Edge)

TruthLens is a Manifest V3 extension built only on standard WebExtension APIs that Chrome and Edge (both Chromium) share.

## What was verified and what was not

| Browser | Status | How |
|---|---|---|
| Chrome (current) | **Tested by hand** on the development machine: popup, upload, heat-map results, forensic report panel, right-click "Analyse with TruthLens". The remaining flows are covered by the 93 automated extension tests, not by a full manual pass | Project owner, Phases 1 to 7 |
| Edge 157 (Windows) | **Automated end-to-end run passed (17/17 checks), headless.** The built extension was loaded into Microsoft Edge with Playwright and the real popup was driven against the live stack: backend/AI/model status, consent gating, image upload, real model result with the limitation notices, PDF and JSON report downloads (JSON fingerprint verified), History listing and deletion, the History-off preference. **Still manual:** the right-click “Analyse with TruthLens” entry and the per-site permission prompt (native menus cannot be automated), video and PDF uploads, theme toggle, and a headed visual check | `npm run e2e` in `extension/` (2026-11-17) |
| Firefox, Safari | Out of scope for V1 | |

## APIs used (all supported by Chrome and Edge MV3)

`chrome.contextMenus`, `chrome.permissions` (optional host permissions), `chrome.runtime` messaging, no `chrome.storage` use (theme preference in `localStorage`, right-click image hand-off in IndexedDB), a module service worker (`background.js`), `fetch`, `Blob` downloads through an anchor element. No `chrome.downloads`, `tabs`, `activeTab`, `history`, `cookies` or `<all_urls>` permission is requested.

Edge reads the same `manifest.json`; the `chrome.*` namespace is also available there.

## Edge test checklist (about 10 minutes)

Run with the stack started (`docs/SETUP.md`) and `extension\dist` loaded at `edge://extensions` (Developer mode, Load unpacked).

1. Popup opens; backend and AI service show UP; the toolbar icon is visible.
2. Upload a JPG with a face: result appears with a score, a risk band and the limitations notice.
3. Upload a short MP4: the timeline of sampled frames appears; open a frame's heat map.
4. Upload a PDF: page results appear.
5. Open History: the analyses are listed; open one; delete one.
6. Download the JSON report and the PDF report; run `python scripts\verify_report.py <file.json>` and expect `MATCH`.
7. On any web page, right-click an image, choose **Analyse with TruthLens**; grant the site permission if asked; click the toolbar icon (its tooltip says an image is ready), review the image, and run the analysis.
8. Switch between dark and light theme with the popup's theme toggle (default is dark; the choice is remembered).
9. Reload the extension at `edge://extensions`; History is still listed (it is stored by the backend, not the browser).

Record the Edge version and the result of each step here when done:

| Step | Result | Edge version / date |
|---|---|---|
| 1 (popup, status), 2 (image result), 5 (History list, delete), 6 (PDF + JSON report, fingerprint) | Passed by `npm run e2e` (automated, headless Edge 157) | 2026-11-17 |
| 3 (video), 4 (PDF), 7 (right-click), 8 (theme), 9 (reload) | _not yet run in Edge_ | |

## Known limits that apply to both browsers

* The right-click feature fetches the image from the page's own site; sites that block cross-origin fetches or serve the image from a login-protected URL will fail with a clear message (the user can still save the image and upload it).
* Extensions cannot read images from `chrome://` pages, the Web Store or other extensions' pages.
* The extension talks only to `localhost`; nothing works until the backend is running.
