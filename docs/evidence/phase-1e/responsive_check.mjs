// Phase 1E responsive/a11y smoke check: horizontal overflow + basic a11y at 3 viewports.
const BASE = "http://localhost:3000";
const PAGES = [
  ["dashboard", "/app"],
  ["referrals", "/app/referrals"],
  ["new-referral", "/app/new"],
  ["workspace", "/app/referrals/DEMO-LC01-CLEAN-CARDIO"],
  ["work-queue", "/app/work-queue"],
  ["tracking", "/app/tracking"],
  ["directory", "/app/directory"],
];
const VIEWPORTS = [
  { name: "1440x900", width: 1440, height: 900 },
  { name: "1366x768", width: 1366, height: 768 },
  { name: "390x844", width: 390, height: 844 },
];

async function waitApp(page) {
  try { await page.waitForLoadState("networkidle", { timeout: 20000 }); }
  catch { await page.waitForTimeout(2500); }
}

export default async function run(page, ui) {
  page.on("dialog", (d) => d.accept());
  const report = {};

  await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded" });
  await page.waitForTimeout(800);
  const snap = await ui.snapshot();
  await ui.fill(snap.match(/@(e\d+) textbox "Username"/)[1], "dr.deshmukh");
  await ui.fill(snap.match(/@(e\d+) textbox "Password"/)[1], "ClinBridgeDemo#2026");
  await ui.click(snap.match(/@(e\d+) button "Sign in"/)[1]);
  await page.waitForURL(/\/app/, { timeout: 20000 });
  await waitApp(page);

  for (const vp of VIEWPORTS) {
    await page.setViewportSize({ width: vp.width, height: vp.height });
    report[vp.name] = {};
    for (const [name, route] of PAGES) {
      await page.goto(`${BASE}${route}`, { waitUntil: "domcontentloaded" });
      await waitApp(page);
      await page.waitForTimeout(500);
      report[vp.name][name] = await page.evaluate(() => {
        const de = document.documentElement;
        const overflowing = [];
        document.querySelectorAll("body *").forEach((el) => {
          const r = el.getBoundingClientRect();
          if (r.width > 0 && (r.right > de.clientWidth + 1 || r.left < -1)) {
            const cls = (el.className && el.className.baseVal !== undefined ? el.className.baseVal : el.className || "").toString().slice(0, 60);
            overflowing.push(`${el.tagName.toLowerCase()}.${cls} right=${Math.round(r.right)}`);
          }
        });
        const inputsNoLabel = [...document.querySelectorAll("input,select,textarea")].filter((el) => {
          if (el.type === "hidden") return false;
          return !(el.id && document.querySelector(`label[for="${el.id}"]`)) && !el.getAttribute("aria-label") && !el.getAttribute("aria-labelledby");
        }).length;
        return {
          scrollWidth: de.scrollWidth,
          clientWidth: de.clientWidth,
          horizontalOverflow: de.scrollWidth > de.clientWidth + 1,
          overflowCount: overflowing.length,
          overflowSample: overflowing.slice(0, 3),
          unlabeledInputs: inputsNoLabel,
          h1: document.querySelector("h1")?.textContent?.trim() || null,
        };
      });
    }
  }
  return report;
}
