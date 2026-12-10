// Browser end-to-end test: loads the BUILT extension (dist/) into Chromium, opens the real popup and drives it against a RUNNING stack
// (Java backend + AI service + trained model). Nothing is mocked.
//
//   npm run build && node e2e/e2e.mjs [--image path.png] [--headed]
//
// Defaults: backend http://localhost:8081 (the extension build's VITE_API_BASE_URL), a Celeb-DF test crop if the dataset folder exists,
// otherwise pass --image with any face photo.
import { chromium } from "playwright";
import { createHash } from "node:crypto";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const dist = path.resolve(here, "..", "dist");
const BASE = process.env.TRUTHLENS_API ?? "http://localhost:8081";
const args = process.argv.slice(2);
const headed = args.includes("--headed");
const imageArg = args.includes("--image") ? args[args.indexOf("--image") + 1] : null;
const DEFAULT_IMAGE = process.env.E2E_IMAGE ?? ""; // path to any face photo; or pass --image

const results = [];
const check = (name, ok, detail = "") => {
  results.push({ name, ok });
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? `  [${detail}]` : ""}`);
  return ok;
};

async function api(pathname, init) {
  const r = await fetch(`${BASE}${pathname}`, init);
  return { status: r.status, body: r.headers.get("content-type")?.includes("json") ? await r.json().catch(() => null) : null };
}

async function main() {
  if (!fs.existsSync(path.join(dist, "manifest.json"))) throw new Error("extension/dist not found: run `npm run build` first");
  const health = await api("/api/v1/health");
  if (!check("stack is up with the model loaded", health.body?.status === "UP" && health.body?.aiService?.modelLoaded === true, health.body?.status)) {
    console.log("Start the stack first (scripts/dev-start.ps1).");
    process.exit(1);
  }

  const imagePath = imageArg ?? (fs.existsSync(DEFAULT_IMAGE) ? DEFAULT_IMAGE : null);
  if (!imagePath) throw new Error("pass --image <face image> (the default test crop was not found)");

  const profile = fs.mkdtempSync(path.join(os.tmpdir(), "truthlens-e2e-"));
  const context = await chromium.launchPersistentContext(profile, {
    channel: process.env.E2E_CHANNEL ?? "msedge", // a full browser (not the headless shell, which cannot load extensions)
    headless: !headed,
    ignoreDefaultArgs: ["--disable-extensions"],
    args: [`--disable-extensions-except=${dist}`, `--load-extension=${dist}`, ...(headed ? [] : ["--headless=new"])],
    acceptDownloads: true,
    viewport: { width: 460, height: 1000 },
  });
  const created = [];
  try {
    let [worker] = context.serviceWorkers();
    if (!worker) worker = await context.waitForEvent("serviceworker", { timeout: 15000 });
    const extId = new URL(worker.url()).host;
    check("extension loaded and its service worker started", /^[a-p]{32}$/.test(extId), extId);

    const page = await context.newPage();
    const pageErrors = [];
    page.on("pageerror", (e) => pageErrors.push(String(e)));
    await page.goto(`chrome-extension://${extId}/popup.html`);
    await page.getByText("UP").first().waitFor({ timeout: 15000 });
    check("popup shows backend and AI service UP and the model loaded", (await page.getByText("UP").count()) >= 2 && (await page.getByText("Loaded").count()) >= 1);

    // ---- 1. upload an image with consent, wait for the real result ------------------------------------------------------------
    const analyseBtn = page.getByRole("button", { name: "Analyse media" });
    check("Analyse is disabled before a file and consent", await analyseBtn.isDisabled());
    await page.getByLabel("Media file").setInputFiles(imagePath);
    check("Analyse stays disabled without consent", await analyseBtn.isDisabled());
    await page.getByRole("checkbox").check();
    await analyseBtn.click();
    await page.getByText("Completed").first().waitFor({ timeout: 60000 });
    const body = await page.locator("main").innerText();
    check("result shows the authenticity score and an assessment", /AI authenticity score:\s*\d+/.test(body) && /Assessment:/.test(body));
    check("result carries the limitation notice and not-proof wording", /Read this result with care/.test(body) && /not forensic or legal proof/i.test(body));
    check("no MOCK label appears (real model)", !/MOCK/.test(body.replace("Placeholder values are always labelled MOCK.", "")));

    // newest analysis id from the API (the popup does not display it)
    const list1 = await api("/api/v1/analyses?limit=5");
    const mine = list1.body?.[0];
    created.push(mine?.analysisId);
    check("analysis exists in the service and is COMPLETED", mine?.status === "COMPLETED", mine?.analysisId);

    // ---- 2. reports ---------------------------------------------------------------------------------------------------------------
    const [pdfDl] = await Promise.all([page.waitForEvent("download", { timeout: 60000 }), page.getByRole("button", { name: "Download PDF report" }).click()]);
    const pdfPath = await pdfDl.path();
    const pdfBytes = fs.readFileSync(pdfPath);
    check("PDF report downloads and is a PDF", pdfBytes.subarray(0, 5).toString() === "%PDF-" && pdfBytes.length > 2000, `${pdfBytes.length} bytes`);
    const [jsonDl] = await Promise.all([page.waitForEvent("download", { timeout: 60000 }), page.getByRole("button", { name: "Download JSON report" }).click()]);
    const doc = JSON.parse(fs.readFileSync(await jsonDl.path(), "utf8"));
    const compact = JSON.stringify(doc.report);
    check("JSON report fingerprint verifies independently", createHash("sha256").update(compact, "utf8").digest("hex") === doc.integrity.digest);

    // ---- 3. history ---------------------------------------------------------------------------------------------------------------
    await page.getByRole("tab", { name: "History" }).click();
    const fname = path.basename(imagePath);
    await page.getByText(fname).first().waitFor({ timeout: 15000 });
    check("analysis is listed in History", true);
    await page.getByRole("button", { name: `Delete ${fname}` }).first().click();
    await page.waitForFunction((n) => !document.body.innerText.includes(n) || document.querySelectorAll("section[aria-label='Analysis history'] article").length === 0, fname, { timeout: 15000 }).catch(() => {});
    await new Promise((r) => setTimeout(r, 1000));
    const gone = await api(`/api/v1/analyses/${created[0]}`);
    check("deleting in History removes it from the service (404)", gone.status === 404, String(gone.status));

    // ---- 4. History switched off -----------------------------------------------------------------------------------------------
    await page.getByRole("tab", { name: "Analyse" }).click();
    await page.getByRole("button", { name: "Analyse another file" }).click(); // the finished result is still on screen
    await page.getByRole("switch", { name: "Keep analyses in History" }).click();
    check("History-off notice is shown", (await page.getByText("History is off").count()) > 0);
    await page.getByLabel("Media file").setInputFiles(imagePath);
    await page.getByRole("checkbox").check();
    await page.getByRole("button", { name: "Analyse media" }).click();
    await page.getByText("Completed").first().waitFor({ timeout: 60000 });
    const list2 = await api("/api/v1/analyses?limit=5");
    const transient = list2.body?.[0]?.analysisId;
    created.push(transient);
    check("result made with History off exists while it is on screen", !!transient && transient !== created[0]);
    await page.getByRole("button", { name: "Analyse another file" }).click();
    await new Promise((r) => setTimeout(r, 1500));
    const gone2 = await api(`/api/v1/analyses/${transient}`);
    check("leaving the result deletes it from the service (404)", gone2.status === 404, String(gone2.status));

    check("popup raised no uncaught page errors", pageErrors.length === 0, pageErrors[0] ?? "");
  } finally {
    for (const id of created) if (id) await fetch(`${BASE}/api/v1/analyses/${id}`, { method: "DELETE" }).catch(() => {});
    await context.close();
    fs.rmSync(profile, { recursive: true, force: true });
  }
  const failed = results.filter((r) => !r.ok);
  console.log(`\n${results.length - failed.length}/${results.length} checks passed`);
  process.exit(failed.length ? 1 : 0);
}

main().catch((e) => {
  console.error("E2E crashed:", e.message);
  process.exit(2);
});
