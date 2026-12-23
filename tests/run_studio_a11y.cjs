"use strict";
// Usage: node tests/run_studio_a11y.cjs PYTHON PLAYWRIGHT_CORE CHROMIUM [COMPILER_PYTHON]
// Accessibility checks on the Studio pages, with Scenario D and the example of flow.html loaded: language and title, unique ids, resolvable label
// references, accessible names, heading order, table headers, text contrast (WCAG 2.1 AA), keyboard focus, scrollable
// regions and reflow at 320 px. Own rules, not a full WCAG audit and no screen reader run. Every rule must also
// catch a violation injected into the page.

const assert = require("node:assert/strict");
const { spawn } = require("node:child_process");
const { createHash, randomBytes } = require("node:crypto");
const { once } = require("node:events");
const fs = require("node:fs/promises");
const path = require("node:path");
const { createInterface } = require("node:readline");

const root = path.resolve(__dirname, "..");
const [python, playwright, executablePath, compilerPython = python] = process.argv.slice(2);
const hash = (bytes) => createHash("sha256").update(bytes).digest("hex");

function staticRules() {
  const problems = [];
  const add = (rule, element, detail = "") => problems.push({ rule, detail,
    element: element.id ? `#${element.id}` : element.outerHTML.slice(0, 90) });
  const visible = (e) => e.checkVisibility({ visibilityProperty: true }) && e.getClientRects().length > 0;
  const all = [...document.querySelectorAll("body *")];
  if (!document.documentElement.lang) add("language", document.documentElement);
  if (!document.title.trim()) add("title", document.documentElement);
  const ids = new Map();
  for (const e of document.querySelectorAll("[id]")) ids.set(e.id, (ids.get(e.id) || 0) + 1);
  for (const [id, count] of ids) if (count > 1) add("unique-id", document.getElementById(id), `${count} times`);
  for (const e of all) {
    for (const name of ["for", "aria-labelledby", "aria-describedby", "aria-controls"]) {
      for (const id of (e.getAttribute(name) || "").split(/\s+/).filter(Boolean)) {
        if (!ids.has(id)) add("label-reference", e, `${name}=${id}`);
      }
    }
  }
  let level = 0;
  for (const h of [...document.querySelectorAll("h1, h2, h3, h4, h5, h6")].filter(visible)) {
    const next = Number(h.tagName[1]);
    if (next > level + 1) add("heading-order", h, `h${level} to h${next}`);
    level = next;
  }
  if ([...document.querySelectorAll("h1")].filter(visible).length !== 1) add("one-h1", document.body);
  for (const table of [...document.querySelectorAll("table")].filter(visible)) {
    if (!table.caption && !table.getAttribute("aria-label") && !table.getAttribute("aria-labelledby")) add("table-name", table);
    for (const th of table.querySelectorAll("th")) if (!["col", "row"].includes(th.scope)) add("table-header-scope", th, th.textContent);
    for (const row of table.tBodies[0]?.rows ?? []) if (!row.querySelector("th[scope=row]")) add("table-row-header", table, row.textContent.slice(0, 40));
  }
  for (const e of all.filter(visible)) {
    const style = getComputedStyle(e);
    if (/auto|scroll/.test(style.overflowX + style.overflowY) && e.tabIndex < 0 &&
      (e.scrollWidth > e.clientWidth || e.scrollHeight > e.clientHeight)) add("scroll-region-focus", e);
  }
  const parse = (color) => { const v = color.match(/[\d.]+/g).map(Number); return { rgb: v.slice(0, 3), a: v[3] ?? 1 }; };
  const over = (top, bottom) => top.rgb.map((c, i) => c * top.a + bottom[i] * (1 - top.a));
  const luminance = (rgb) => rgb.map((c) => c / 255).map((c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4))
    .reduce((sum, c, i) => sum + c * [0.2126, 0.7152, 0.0722][i], 0);
  const ratio = (a, b) => { const [x, y] = [luminance(a), luminance(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };
  // All backgrounds text can sit on: a gradient contributes each of its colour stops.
  const backgrounds = (e) => {
    if (!e) return [[255, 255, 255]];
    const style = getComputedStyle(e);
    let under = backgrounds(e.parentElement);
    const color = parse(style.backgroundColor);
    if (color.a > 0) under = under.map((u) => over(color, u));
    const stops = (style.backgroundImage.match(/rgba?\([^)]*\)/g) || []).map(parse);
    return stops.length ? under.flatMap((u) => stops.map((s) => over(s, u))) : under;
  };
  let texts = 0;
  let lowest = 21;
  for (const e of all.filter(visible)) {
    if (e.closest("[disabled]") || e.tagName === "OPTION") continue;
    if (![...e.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim())) continue;
    const style = getComputedStyle(e);
    const size = parseFloat(style.fontSize);
    const need = size >= 24 || (size >= 18.66 && Number(style.fontWeight) >= 700) ? 3 : 4.5;
    const color = parse(style.color);
    const got = Math.min(...backgrounds(e).map((b) => ratio(over(color, b), b)));
    texts += 1;
    lowest = Math.min(lowest, got);
    if (got < need) add("contrast", e, `${got.toFixed(2)} below ${need}: ${e.textContent.trim().slice(0, 30)}`);
  }
  if (document.documentElement.scrollWidth > document.documentElement.clientWidth) {
    add("reflow", document.documentElement, `${document.documentElement.scrollWidth} wide in ${document.documentElement.clientWidth}`);
  }
  return { problems, texts, lowest };
}

const NAMED = new Set(["button", "link", "textbox", "combobox", "slider", "checkbox", "image", "img", "region", "table", "navigation"]);
async function nameRule(page) {
  const session = await page.context().newCDPSession(page);
  const { nodes } = await session.send("Accessibility.getFullAXTree");
  await session.detach();
  const named = nodes.filter((n) => !n.ignored && NAMED.has(n.role?.value));
  return { checked: named.length, problems: named.filter((n) => !n.name?.value?.trim())
    .map((n) => ({ rule: "accessible-name", element: n.role.value, detail: "" })) };
}

async function keyboardRule(page) {
  await page.evaluate(() => { document.activeElement?.blur(); window.scrollTo(0, 0);
    window.a11yExpected = [...document.querySelectorAll("a[href], button, input, select, textarea, [tabindex='0']")]
      .filter((e) => !e.disabled && e.tabIndex >= 0 && e.checkVisibility({ visibilityProperty: true })); });
  const count = await page.evaluate(() => window.a11yExpected.length);
  const problems = [];
  const seen = new Set();
  for (let i = 0; i < count + 5; i += 1) {
    await page.keyboard.press("Tab");
    const stop = await page.evaluate(() => { const e = document.activeElement; const s = getComputedStyle(e);
      return { index: window.a11yExpected.indexOf(e), html: e.id ? `#${e.id}` : e.outerHTML.slice(0, 90),
        ring: s.outlineStyle !== "none" && parseFloat(s.outlineWidth) > 0 }; });
    if (stop.index < 0) continue;
    seen.add(stop.index);
    if (!stop.ring) problems.push({ rule: "focus-visible", element: stop.html, detail: "" });
  }
  const missed = await page.evaluate((s) => window.a11yExpected.filter((_, i) => !s.includes(i))
    .map((e) => (e.id ? `#${e.id}` : e.outerHTML.slice(0, 90))), [...seen]);
  problems.push(...missed.map((element) => ({ rule: "keyboard-reach", element, detail: "" })));
  return { checked: count, problems };
}

// One injected violation per rule; each must be reported.
const controls = {
  language: () => document.documentElement.removeAttribute("lang"),
  title: () => { document.title = " "; },
  "unique-id": () => document.body.insertAdjacentHTML("beforeend", '<p id="a11y-x">a</p><p id="a11y-x">b</p>'),
  "label-reference": () => document.body.insertAdjacentHTML("beforeend", '<label for="a11y-none">a</label>'),
  "heading-order": () => document.querySelector("main").insertAdjacentHTML("beforeend", "<h6>a</h6>"),
  "one-h1": () => document.body.insertAdjacentHTML("beforeend", "<h1>a</h1>"),
  "table-name": () => document.body.insertAdjacentHTML("beforeend", "<table><tbody><tr><th scope='row'>a</th></tr></tbody></table>"),
  "table-header-scope": () => document.body.insertAdjacentHTML("beforeend", "<table aria-label='a'><thead><tr><th>a</th></tr></thead></table>"),
  "table-row-header": () => document.body.insertAdjacentHTML("beforeend", "<table aria-label='a'><tbody><tr><td>a</td></tr></tbody></table>"),
  "scroll-region-focus": () => document.body.insertAdjacentHTML("beforeend", "<div style='overflow:auto;width:50px;height:20px'><p style='width:400px'>a</p></div>"),
  contrast: () => document.body.insertAdjacentHTML("beforeend", "<p style='color:#445'>low</p>"),
  reflow: () => document.body.insertAdjacentHTML("beforeend", "<div style='width:9000px'>a</div>"),
  "accessible-name": () => document.body.insertAdjacentHTML("beforeend", "<button></button>"),
  "focus-visible": () => document.body.insertAdjacentHTML("afterbegin", "<button style='outline:none !important'>a</button>"),
  "keyboard-reach": () => document.body.insertAdjacentHTML("afterbegin", "<button onfocus='this.blur()'>a</button>"),
};

async function main() {
  const { chromium } = require(path.resolve(playwright));
  const stamp = new Date().toISOString().replace(/[-:]/g, "").replace(/\.\d{3}Z$/, "Z");
  const id = `k6-studio-a11y-${stamp}-${randomBytes(4).toString("hex")}`;
  const folder = path.join(root, "evidence", id);
  await fs.mkdir(folder);
  const receipt = { run_id: id, exit: 1, evidence_level: "HOST_TESTS", command: process.argv,
    scope: "own rules on the three Studio pages with Scenario D and the example of flow.html loaded; not a full WCAG audit, no screen reader run",
    software_sha256: {}, files_sha256: {} };
  let child, browser;
  let log = "";
  const report = { pages: {}, controls: {} };
  try {
    for (const name of ["serve.py", "dist/index.html", "dist/showcase.html", "dist/flow.html", "dist/flow.js", "dist/report.js", "dist/studio.js", "dist/build.js", "dist/style.css"]) {
      receipt.software_sha256[`packages/fault-studio/${name}`] = hash(await fs.readFile(path.join(root, "packages/fault-studio", name)));
    }
    receipt.software_sha256["tests/run_studio_a11y.cjs"] = hash(await fs.readFile(__filename));
    child = spawn(python, ["-B", "packages/fault-studio/serve.py", "--port", "0", "--compiler-python", compilerPython], { cwd: root, stdio: ["ignore", "pipe", "pipe"] });
    const stopped = once(child, "close");
    child.stderr.on("data", (data) => { log += data; });
    const [url] = await Promise.race([once(createInterface({ input: child.stdout }), "line"), stopped]);
    assert.match(String(url), /^http:\/\/127\.0\.0\.1:\d+\/$/, log);
    browser = await chromium.launch({ executablePath });
    receipt.browser = `Playwright Chromium ${browser.version()}`;
    async function open(name, width) {
      const page = await browser.newPage({ viewport: { width, height: 1000 } });
      await page.goto(new URL(name, url).href);
      if (name === "index.html") {
        await page.locator("#load-scenario-d").click();
        await page.getByRole("status").filter({ hasText: "情境 D 收據核對通過" }).waitFor();
        await page.locator("#load-release").click();
        await page.locator("#release-result").waitFor({ timeout: 60000 });
      }
      if (name === "flow.html") {
        await page.getByRole("button", { name: "試這個例子" }).click();
        await page.locator("#result").waitFor({ timeout: 90000 });
      }
      return page;
    }
    for (const name of ["index.html", "showcase.html", "flow.html"]) {
      for (const width of [1440, 320]) {
        const page = await open(name, width);
        const rules = await page.evaluate(staticRules);
        const names = await nameRule(page);
        const keyboard = await keyboardRule(page);
        report.pages[`${name} ${width}px`] = { texts: rules.texts, lowest_contrast: Number(rules.lowest.toFixed(2)),
          named_elements: names.checked, focus_stops: keyboard.checked,
          problems: [...rules.problems, ...names.problems, ...keyboard.problems] };
        await page.close();
      }
    }
    for (const [rule, inject] of Object.entries(controls)) {
      const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
      await page.goto(new URL("showcase.html", url).href);
      const run = async () => (rule === "accessible-name" ? (await nameRule(page)).problems :
        ["focus-visible", "keyboard-reach"].includes(rule) ? (await keyboardRule(page)).problems :
          (await page.evaluate(staticRules)).problems).filter((p) => p.rule === rule).length;
      const before = await run();
      await page.evaluate(inject);
      report.controls[rule] = await run() > before;
      await page.close();
    }
    const problems = Object.values(report.pages).flatMap((p) => p.problems);
    receipt.summary = { problems: problems.length, controls_caught: Object.values(report.controls).filter(Boolean).length,
      controls: Object.keys(controls).length };
    assert.ok(Object.values(report.controls).every(Boolean), "a rule missed its injected violation: " + JSON.stringify(report.controls));
    assert.equal(problems.length, 0, "accessibility problems found");
    receipt.exit = 0;
  } catch (error) {
    receipt.error = String(error).slice(0, 2000);
    process.exitCode = 1;
  } finally {
    if (browser) await browser.close();
    if (child && child.exitCode === null && child.signalCode === null) {
      const stopped = once(child, "close");
      child.kill();
      await stopped;
    }
    await fs.writeFile(path.join(folder, "report.json"), JSON.stringify(report, null, 2) + "\n");
    receipt.files_sha256["report.json"] = hash(await fs.readFile(path.join(folder, "report.json")));
    await fs.writeFile(path.join(folder, "receipt.json"), JSON.stringify(receipt, null, 2) + "\n");
    for (const [page, r] of Object.entries(report.pages)) {
      console.log(page, `texts ${r.texts}, lowest contrast ${r.lowest_contrast}, named ${r.named_elements}, focus stops ${r.focus_stops}, problems ${r.problems.length}`);
      for (const p of r.problems) console.log("  ", p.rule, p.element, p.detail);
    }
    console.log("controls", JSON.stringify(report.controls), receipt.error || "");
    console.log(id);
  }
}

main();
