// One-off: dr.rao acknowledges DEMO-LC05 via the real UI (accepts confirm dialog).
import fs from "node:fs";
import path from "node:path";

const OUT = "C:\\Users\\dell\\OneDrive\\Desktop\\clynora-main\\docs\\evidence\\phase-1e";
fs.mkdirSync(OUT, { recursive: true });
const BASE = "http://localhost:3000";

async function waitApp(page) {
  try { await page.waitForLoadState("networkidle", { timeout: 20000 }); }
  catch { await page.waitForTimeout(2500); }
}

export default async function run(page, ui) {
  page.on("dialog", (d) => d.accept());
  const results = {};

  await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded" });
  await page.waitForTimeout(800);
  const snap = await ui.snapshot();
  await ui.fill(snap.match(/@(e\d+) textbox "Username"/)[1], "dr.rao");
  await ui.fill(snap.match(/@(e\d+) textbox "Password"/)[1], "ClinBridgeDemo#2026");
  await ui.click(snap.match(/@(e\d+) button "Sign in"/)[1]);
  await page.waitForURL(/\/app/, { timeout: 20000 });
  await waitApp(page);

  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto(`${BASE}/app/referrals/DEMO-LC05-MESSY-SHORTH`, { waitUntil: "domcontentloaded" });
  await waitApp(page);
  await page.waitForTimeout(800);
  await page.screenshot({ path: path.join(OUT, "1440x900-receiver-workspace-before-ack.png") });

  const snap2 = await ui.snapshot();
  const ackRef = snap2.match(/@(e\d+) button "Acknowledge receipt"/)?.[1];
  if (!ackRef) return { error: "acknowledge button not found", snap: snap2.slice(0, 2000) };
  await ui.click(ackRef);
  await page.waitForTimeout(3500);
  await page.screenshot({ path: path.join(OUT, "1440x900-receiver-workspace-after-ack.png") });

  results.state = await page.evaluate(async () => {
    const token = localStorage.getItem("clinbridge_token");
    const r = await fetch("http://127.0.0.1:8000/api/referrals/DEMO-LC05-MESSY-SHORTH", {
      headers: { Authorization: `Bearer ${token}` },
    });
    const j = await r.json();
    return { status: j.status, acknowledged_by: j.acknowledged_by, acknowledged_at: j.acknowledged_at };
  });
  return results;
}
