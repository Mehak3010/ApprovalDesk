// Accessibility audit with axe-core across the main pages (README, gap 4).
//
// It logs in ONCE per role because the login endpoint is deliberately rate
// limited, then reuses the session and runs axe-core on each page.
//
// One-time setup (kept out of the repo):
//   npm install puppeteer axe-core
// Run (with the Django dev server on http://127.0.0.1:8000 and seeded data):
//   node benchmarks/a11y_audit.js
//
// Results are written to benchmarks/out/axe_results.json (gitignored).

const fs = require("fs");
const path = require("path");
const puppeteer = require("puppeteer");

const BASE = process.env.A11Y_BASE_URL || "http://127.0.0.1:8000";
const PASSWORD = process.env.A11Y_PASSWORD || "demo-pass-1234";
const AXE = fs.readFileSync(require.resolve("axe-core/axe.min.js"), "utf8");
const OUT_DIR = path.join(__dirname, "out");

async function auditPage(page, url) {
  const resp = await page.goto(BASE + url, { waitUntil: "networkidle0" });
  await page.evaluate(AXE);
  const res = await page.evaluate(async () => await window.axe.run(document));
  return {
    status: resp ? resp.status() : null,
    violation_count: res.violations.length,
    violations: res.violations.map((v) => ({
      id: v.id,
      impact: v.impact,
      help: v.help,
      nodes: v.nodes.length,
    })),
  };
}

async function login(page, username) {
  await page.goto(`${BASE}/accounts/login/`, { waitUntil: "networkidle0" });
  await page.type("#id_username", username);
  await page.type("#id_password", PASSWORD);
  await Promise.all([
    page.waitForNavigation({ waitUntil: "networkidle0" }),
    page.click("button[type=submit], input[type=submit]"),
  ]);
}

async function firstDetailUrl(page) {
  await page.goto(`${BASE}/queue/`, { waitUntil: "networkidle0" });
  return await page.evaluate(() => {
    const link = [...document.querySelectorAll("a")].find((el) =>
      /^\/requests\/\d+\/$/.test(el.getAttribute("href") || "")
    );
    return link ? link.getAttribute("href") : null;
  });
}

async function runSession(browser, username, pages) {
  const page = await browser.newPage();
  await login(page, username);
  const out = [];
  for (const cfg of pages) {
    out.push([`${cfg.name} (${username})`, await auditPage(page, cfg.url)]);
  }
  await page.close();
  return out;
}

(async () => {
  const browser = await puppeteer.launch({
    headless: "new",
    args: ["--no-sandbox", "--disable-setuid-sandbox"],
  });
  const results = {};

  const anon = await browser.newPage();
  results["login"] = await auditPage(anon, "/accounts/login/");
  await anon.close();

  const probe = await browser.newPage();
  await login(probe, "approver_finance");
  const detail = await firstDetailUrl(probe);
  await probe.close();

  const rows = [
    ...(await runSession(browser, "approver_finance", [
      { name: "approval_queue", url: "/queue/" },
      { name: "request_detail", url: detail },
      { name: "monthly_report", url: "/reports/monthly/" },
      { name: "audit_log", url: "/audit/" },
    ])),
    ...(await runSession(browser, "requester_finance", [
      { name: "my_requests", url: "/requests/" },
      { name: "request_form", url: "/requests/new/" },
    ])),
  ];
  for (const [name, r] of rows) results[name] = r;

  await browser.close();

  fs.mkdirSync(OUT_DIR, { recursive: true });
  fs.writeFileSync(path.join(OUT_DIR, "axe_results.json"), JSON.stringify(results, null, 2));

  for (const [name, r] of Object.entries(results)) {
    console.log(`${name}: HTTP ${r.status} - ${r.violation_count} violation(s)`);
  }
})();
