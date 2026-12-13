// Loads the built extension, analyses a pasted-face image and saves screenshots of the result and of the "Neck/jaw" view.
//   node e2e/paste_screenshot.mjs <image> <output folder>
import { chromium } from "playwright";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const [image, outDir] = process.argv.slice(2);
const dist = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "dist");
const profile = fs.mkdtempSync(path.join(os.tmpdir(), "truthlens-shot-"));
const context = await chromium.launchPersistentContext(profile, {
  channel: "msedge", headless: true, ignoreDefaultArgs: ["--disable-extensions"],
  args: [`--disable-extensions-except=${dist}`, `--load-extension=${dist}`, "--headless=new"], viewport: { width: 460, height: 1500 },
});
try {
  let [worker] = context.serviceWorkers();
  if (!worker) worker = await context.waitForEvent("serviceworker", { timeout: 15000 });
  const page = await context.newPage();
  await page.goto(`chrome-extension://${new URL(worker.url()).host}/popup.html`);
  await page.getByText("UP").first().waitFor({ timeout: 15000 });
  await page.getByLabel("Media file").setInputFiles(image);
  await page.getByRole("checkbox").check();
  await page.getByRole("button", { name: "Analyse media" }).click();
  await page.getByText("Completed").first().waitFor({ timeout: 60000 });
  await page.getByRole("note", { name: "Pasted-face check" }).waitFor({ timeout: 5000 });
  await page.screenshot({ path: path.join(outDir, "extension_result.png"), fullPage: true });
  console.log("paste notice:", (await page.getByRole("note", { name: "Pasted-face check" }).innerText()).replace(/\s+/g, " "));
  const neck = page.getByRole("button", { name: "Neck/jaw" });
  if (await neck.count()) {
    await neck.click();
    await page.screenshot({ path: path.join(outDir, "extension_neck_jaw_view.png"), fullPage: true });
    console.log("neck/jaw view shown");
  }
  // clean up what this created
  const list = await (await fetch("http://localhost:8081/api/v1/analyses?limit=1")).json();
  if (list[0]) await fetch(`http://localhost:8081/api/v1/analyses/${list[0].analysisId}`, { method: "DELETE" });
} finally {
  await context.close();
}
