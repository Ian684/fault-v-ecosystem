"use strict";
// Usage: node tests/record_studio_scenario_d.cjs PYTHON PLAYWRIGHT_CORE CHROMIUM
// Records the real FaultStudio interface as an animated WebP: open the workbench, load Scenario D from the local
// service, then walk through G10, the G10b ECG panel and both confusion matrices. Frames are page screenshots;
// nothing is drawn on top of them. A timed transcript is written next to the recording. The WebP is encoded by the `python` on PATH, which needs Pillow.

const assert = require("node:assert/strict");
const { execFileSync, spawn } = require("node:child_process");
const { createHash, randomBytes } = require("node:crypto");
const { once } = require("node:events");
const fs = require("node:fs/promises");
const path = require("node:path");
const { createInterface } = require("node:readline");

const root = path.resolve(__dirname, "..");
const [python, playwright, executablePath] = process.argv.slice(2);
const hash = (bytes) => createHash("sha256").update(bytes).digest("hex");
const encoder = `from PIL import Image
from io import BytesIO
import base64, json, sys
items = json.load(sys.stdin)
images = [Image.open(BytesIO(base64.b64decode(i['png']))).convert('RGB') for i in items]
images[0].save(sys.argv[1], save_all=True, append_images=images[1:], duration=[i['duration'] for i in items], loop=0, quality=80, method=4)
with Image.open(sys.argv[1]) as result:
    assert result.is_animated and result.size == (1200, 800)
    print(result.n_frames)
`;

async function main() {
  const { chromium } = require(path.resolve(playwright));
  const stamp = new Date().toISOString().replace(/[-:]/g, "").replace(/\.\d{3}Z$/, "Z");
  const id = `k6-studio-recording-${stamp}-${randomBytes(4).toString("hex")}`;
  let child, browser;
  let log = "";
  try {
    child = spawn(python, ["-B", "packages/fault-studio/serve.py", "--port", "0"], { cwd: root, stdio: ["ignore", "pipe", "pipe"] });
    const stopped = once(child, "close");
    child.stderr.on("data", (data) => { log += data; });
    const [url] = await Promise.race([once(createInterface({ input: child.stdout }), "line"), stopped]);
    assert.match(String(url), /^http:\/\/127\.0\.0\.1:\d+\/$/, log);
    browser = await chromium.launch({ executablePath });
    const page = await browser.newPage({ viewport: { width: 1200, height: 800 } });
    const errors = [];
    page.on("pageerror", (error) => errors.push(String(error)));
    const frames = [];
    const steps = [];
    let elapsed = 0;
    const step = (text) => steps.push({ at_ms: elapsed, text });
    const shot = async (duration) => { elapsed += duration; return frames.push({ duration, png: (await page.screenshot()).toString("base64") }); };
    async function scrollTo(selector, hold, text) {
      step(text);
      const from = await page.evaluate(() => window.scrollY);
      const to = await page.locator(selector).evaluate((e) => Math.min(e.getBoundingClientRect().top + window.scrollY - 70,
        document.documentElement.scrollHeight - window.innerHeight));
      for (let i = 1; i <= 6; i += 1) {
        await page.evaluate((y) => window.scrollTo(0, y), from + (to - from) * (1 - (1 - i / 6) ** 2));
        await shot(i === 6 ? hold : 70);
      }
    }
    await page.goto(url);
    await page.getByRole("heading", { name: "韌體啟動回放" }).waitFor();
    await page.locator("#v2-panel").waitFor();
    step("開啟 FaultStudio 波形工作台");
    await shot(1500);
    await scrollTo("#load-scenario-d", 900, "捲到「核對情境 D 研究證據」");
    await page.locator("#load-scenario-d").focus();
    step("按下按鈕，本機服務核對固定的稽核收據，顯示「情境 D 收據核對通過」");
    await shot(500);
    await page.locator("#load-scenario-d").click();
    await page.getByRole("status").filter({ hasText: "情境 D 收據核對通過" }).waitFor();
    await shot(1300);
    await scrollTo("#scenario-d-g10-title", 2600, "G10 語音重算：R01 與 R05 支持，R02、R03、R04 不支持");
    await scrollTo("#scenario-d-g10b-title", 3200, "G10b 心電圖：INT8 準確率與主模型混淆矩陣，HYP 召回率 0%");
    await scrollTo("#scenario-d-g10b-confusion-ecg5_gap-title", 3200, "對照模型混淆矩陣、G10b-R 支持、G10b-J 不支持，以及 K4_50 實板結果");
    await scrollTo("#scenario-d-sources", 1800, "畫面用到的收據編號");
    assert.equal(await page.locator("#scenario-d-g10b-confusion-ecg5_flat tr").count(), 5);
    assert.deepEqual(errors, []);
    const folder = path.join(root, "evidence", id);
    await fs.mkdir(folder);
    const file = path.join(folder, "scenario-d.webp");
    const stored = Number(execFileSync("python", ["-c", encoder, file], { input: JSON.stringify(frames), maxBuffer: 1 << 28 }));
    const clock = (ms) => `${(ms / 1000).toFixed(1).padStart(4)} s`;
    await fs.writeFile(path.join(folder, "transcript.md"), "# FaultStudio 情境 D 操作錄影文字稿\n\n畫面是本機服務的實際介面，數字來自固定的稽核收據。\n\n" +
      steps.map((s) => `- ${clock(s.at_ms)}　${s.text}`).join("\n") + "\n");
    const receipt = { run_id: id, exit: 0, evidence_level: "UI_RECORDING", source: "Screenshots of the served FaultStudio UI, no overlays",
      browser: browser.version(), captured_frames: frames.length, stored_frames: stored,
      duration_ms: frames.reduce((sum, f) => sum + f.duration, 0), steps, software_sha256: {},
      files_sha256: { "scenario-d.webp": hash(await fs.readFile(file)),
        "transcript.md": hash(await fs.readFile(path.join(folder, "transcript.md"))) } };
    for (const name of ["packages/fault-studio/serve.py", "packages/fault-studio/dist/index.html", "packages/fault-studio/dist/report.js",
      "packages/fault-studio/dist/build.js", "packages/fault-studio/dist/style.css", "tests/record_studio_scenario_d.cjs"]) {
      receipt.software_sha256[name] = hash(await fs.readFile(path.join(root, name)));
    }
    await fs.writeFile(path.join(folder, "receipt.json"), JSON.stringify(receipt, null, 2) + "\n");
    console.log(id, `${frames.length} frames, ${receipt.duration_ms} ms, ${(await fs.stat(file)).size} bytes`);
  } finally {
    if (browser) await browser.close();
    if (child && child.exitCode === null) child.kill();
  }
}

main().catch((error) => { console.error(error); process.exitCode = 1; });
