// Phase 1E browser evidence capture.
// Drives the real running app (frontend :3000 + backend :8000 on the
// isolated demo_lifecycle.db) and captures screenshots per viewport.
// Run: node <skill>/browser.mjs http://localhost:3000/login --script <this file>
import fs from "node:fs";
import path from "node:path";

const OUT = "C:\\Users\\dell\\OneDrive\\Desktop\\clynora-main\\docs\\evidence\\phase-1e";
fs.mkdirSync(OUT, { recursive: true });

const BASE = "http://localhost:3000";
const PASSWORD = "ClinBridgeDemo#2026";

const VIEWPORTS = [
  { name: "1440x900", width: 1440, height: 900 },
  { name: "1366x768", width: 1366, height: 768 },
  { name: "390x844", width: 390, height: 844 },
];

const PAGES = [
  ["dashboard", "/app"],
  ["referrals", "/app/referrals"],
  ["new-referral", "/app/new"],
  ["workspace", "/app/referrals/DEMO-LC01-CLEAN-CARDIO"],
  ["work-queue", "/app/work-queue"],
  ["tracking", "/app/tracking"],
  ["directory", "/app/directory"],
];

async function shot(page, name) {
  const file = path.join(OUT, `${name}.png`);
  await page.screenshot({ path: file, fullPage: false });
  return file;
}

async function waitApp(page) {
  // SPA: wait for either the app shell or a known page marker.
  try {
    await page.waitForLoadState("networkidle", { timeout: 20000 });
  } catch {
    await page.waitForTimeout(2500);
  }
}

async function login(page, ui, username) {
  await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded" });
  await page.waitForTimeout(800);
  const snap = await ui.snapshot();
  const userRef = snap.match(/@(e\d+) textbox "Username"/)?.[1];
  const passRef = snap.match(/@(e\d+) textbox "Password"/)?.[1];
  const btnRef = snap.match(/@(e\d+) button "Sign in"/)?.[1];
  if (!userRef || !passRef || !btnRef) throw new Error("login form not found: " + snap);
  await ui.fill(userRef, username);
  await ui.fill(passRef, PASSWORD);
  await ui.click(btnRef);
  await page.waitForURL(/\/app/, { timeout: 20000 });
  await waitApp(page);
}

async function signOut(page, ui) {
  const snap = await ui.snapshot();
  const ref = snap.match(/@(e\d+) button "Sign out"/)?.[1] || snap.match(/@(e\d+) button \[haspopup\]/)?.[1];
  // Fallback: clear session storage keys directly (same effect as signOut).
  await page.evaluate(() => {
    ["clinbridge_token", "clinbridge_role", "clinbridge_username"].forEach((k) => localStorage.removeItem(k));
  });
}

export default async function run(page, ui) {
  const results = { captured: [], errors: [] };

  // ---- Referring clinician: all pages x all viewports ----
  await login(page, ui, "dr.deshmukh");
  for (const vp of VIEWPORTS) {
    await page.setViewportSize({ width: vp.width, height: vp.height });
    await page.waitForTimeout(400);
    for (const [name, route] of PAGES) {
      try {
        await page.goto(`${BASE}${route}`, { waitUntil: "domcontentloaded" });
        await waitApp(page);
        await page.waitForTimeout(600);
        const f = await shot(page, `${vp.name}-referrer-${name}`);
        results.captured.push(f);
      } catch (e) {
        results.errors.push(`${vp.name} ${name}: ${e.message}`);
      }
    }
  }

  // ---- Receiving clinician: role-specific views at desktop + mobile ----
  await signOut(page, ui);
  await login(page, ui, "dr.rao");
  for (const vp of [VIEWPORTS[0], VIEWPORTS[2]]) {
    await page.setViewportSize({ width: vp.width, height: vp.height });
    await page.waitForTimeout(400);
    for (const [name, route] of [
      ["work-queue", "/app/work-queue"],
      ["tracking", "/app/tracking"],
      ["workspace", "/app/referrals/DEMO-LC05-MESSY-SHORTH"],
    ]) {
      try {
        await page.goto(`${BASE}${route}`, { waitUntil: "domcontentloaded" });
        await waitApp(page);
        await page.waitForTimeout(600);
        const f = await shot(page, `${vp.name}-receiver-${name}`);
        results.captured.push(f);
      } catch (e) {
        results.errors.push(`${vp.name} receiver ${name}: ${e.message}`);
      }
    }
  }

  // ---- Live UI-driven transition: dr.rao acknowledges DEMO-LC05 ----
  try {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto(`${BASE}/app/referrals/DEMO-LC05-MESSY-SHORTH`, { waitUntil: "domcontentloaded" });
    await waitApp(page);
    await page.waitForTimeout(800);
    await shot(page, "1440x900-receiver-workspace-before-ack");

    const snap = await ui.snapshot();
    const ackRef = snap.match(/@(e\d+) button "Acknowledge receipt"/)?.[1];
    if (ackRef) {
      await ui.click(ackRef);
      await page.waitForTimeout(2500);
      await shot(page, "1440x900-receiver-workspace-after-ack");
      const state = await page.evaluate(async () => {
        const token = localStorage.getItem("clinbridge_token");
        const r = await fetch("http://127.0.0.1:8000/api/referrals/DEMO-LC05-MESSY-SHORTH", {
          headers: { Authorization: `Bearer ${token}` },
        });
        const j = await r.json();
        return { status: j.status, acknowledged_by: j.acknowledged_by, acknowledged_at: j.acknowledged_at };
      });
      results.liveTransition = state;
    } else {
      results.errors.push("acknowledge button not found for dr.rao on DEMO-LC05");
    }
  } catch (e) {
    results.errors.push(`live transition: ${e.message}`);
  }

  return results;
}
