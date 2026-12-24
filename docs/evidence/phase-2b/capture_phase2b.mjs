// Phase 2B browser evidence capture — Evidence V2 Intelligence tab.
// Drives the real running app (frontend :3000 + backend :8000 on the
// isolated demo_lifecycle.db reseeded with Evidence V2) and captures
// screenshots of the updated evidence experience.
// Run: NODE_PATH=<n8n node_modules> node capture_phase2b.mjs
import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const { chromium } = require("playwright");

const OUT = path.dirname(new URL(import.meta.url).pathname).replace(/^\/([A-Za-z]:)/, "$1");
fs.mkdirSync(OUT, { recursive: true });

const BASE = "http://localhost:3000";
const BACKEND = "http://127.0.0.1:8000";

// Password comes from backend/.env — never hardcode credentials.
const envText = fs.readFileSync(
  "C:\\Users\\dell\\OneDrive\\Desktop\\clynora-main\\backend\\.env", "utf8");
const PASSWORD = envText.match(/^CLINBRIDGE_DEMO_PASSWORD=(.+)$/m)?.[1]?.trim();
if (!PASSWORD) throw new Error("CLINBRIDGE_DEMO_PASSWORD not found in backend/.env");

const VIEWPORTS = [
  { name: "1440x900", width: 1440, height: 900 },
  { name: "390x844", width: 390, height: 844 },
];

// Referrals chosen to exercise different evidence shapes:
//  - messy shorthand: normalized/shorthand matches, multiple spans
//  - med-allergy:     item-level list evidence + conflicting mentions
//  - missing-info:    explicit unavailable reasons
const TARGETS = [
  ["messy-shorthand", "DEMO-LC05-MESSY-SHORTH"],
  ["med-allergy", "DEMO-LC03-MED-ALLERGY"],
  ["missing-info", "DEMO-LC02-MISSING-INFO"],
];

async function shot(page, name) {
  const file = path.join(OUT, `${name}.png`);
  await page.screenshot({ path: file, fullPage: false });
  console.log("captured", file);
}

async function waitApp(page) {
  try {
    await page.waitForLoadState("networkidle", { timeout: 20000 });
  } catch {
    await page.waitForTimeout(2500);
  }
}

async function login(page, username) {
  await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded" });
  await page.waitForTimeout(800);
  await page.fill('input[name="username"], input#username, input[autocomplete="username"]', username);
  await page.fill('input[type="password"]', PASSWORD);
  await page.click('button[type="submit"], button:has-text("Sign in")');
  await page.waitForURL(/\/app/, { timeout: 20000 });
  await waitApp(page);
}

export default async function run() {
  const browser = await chromium.launch({
    // Reuse the chromium build already present on this machine.
    executablePath: "C:\\Users\\dell\\AppData\\Local\\ms-playwright\\chromium-1248\\chrome-win64\\chrome.exe",
  });
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  const results = { captured: [], errors: [] };

  await login(page, "dr.deshmukh");

  for (const vp of VIEWPORTS) {
    await page.setViewportSize({ width: vp.width, height: vp.height });
    await page.waitForTimeout(400);
    for (const [name, referralId] of TARGETS) {
      try {
        await page.goto(`${BASE}/app/referrals/${referralId}?tab=intelligence`,
          { waitUntil: "domcontentloaded" });
        await waitApp(page);
        await page.waitForTimeout(1200);
        await shot(page, `${vp.name}-intelligence-${name}`);
      } catch (e) {
        results.errors.push(`${vp.name} ${name}: ${e.message}`);
      }
    }
  }

  // Extra: open the sanitized-source highlight disclosure on desktop.
  try {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto(`${BASE}/app/referrals/DEMO-LC05-MESSY-SHORTH?tab=intelligence`,
      { waitUntil: "domcontentloaded" });
    await waitApp(page);
    await page.waitForTimeout(1200);
    const summary = page.locator("summary", { hasText: "Sanitized source" }).first();
    if (await summary.count()) {
      await summary.click();
      await page.waitForTimeout(400);
    }
    await shot(page, "1440x900-intelligence-sanitized-source-open");
  } catch (e) {
    results.errors.push(`sanitized-source detail: ${e.message}`);
  }

  // Verify the API actually returns V2 evidence for a seeded referral.
  try {
    const token = await page.evaluate(() => localStorage.getItem("clinbridge_token"));
    const resp = await page.evaluate(async ({ token, url }) => {
      const r = await fetch(`${url}/api/referrals/DEMO-LC05-MESSY-SHORTH`,
        { headers: { Authorization: `Bearer ${token}` } });
      return r.json();
    }, { token, url: BACKEND });
    const sample = Object.entries(resp.source_evidence || {})
      .find(([, v]) => v && v.field_path && (v.supporting || []).length);
    results.apiEvidenceSample = sample
      ? { field: sample[0], span: sample[1].supporting[0] }
      : null;
    results.evidenceSourceTextPresent = Boolean(resp.evidence_source_text);
  } catch (e) {
    results.errors.push(`api check: ${e.message}`);
  }

  await browser.close();
  console.log(JSON.stringify(results, null, 2));
  return results;
}

run().catch((e) => { console.error(e); process.exit(1); });
