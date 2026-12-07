"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const path = require("node:path");
const { createHash, randomBytes } = require("node:crypto");
const { execFileSync } = require("node:child_process");
const { pathToFileURL } = require("node:url");
const { chromium } = require("../.tooling/studio-browser/node_modules/playwright-core");

async function main() {
  const stamp = new Date().toISOString().replace(/[-:]/g, "").replace(/\.\d{3}Z$/, "Z");
  const run = `k6-studio-animation-${stamp}-${randomBytes(4).toString("hex")}`;
  const folder = path.resolve(__dirname, "..", "evidence", run);
  const source = path.resolve(__dirname, "..", "packages", "fault-studio", "dist");
  const browser = await chromium.launch({ executablePath: process.argv[2] });
  await fs.mkdir(folder);
  try {
    const page = await browser.newPage({ viewport: { width: 1200, height: 800 } });
    const errors = [];
    page.on("pageerror", (error) => errors.push(String(error)));
    const frames = [];
    const controls = [];
    async function capture(duration) {
      frames.push({ duration, png: (await page.screenshot()).toString("base64") });
    }
    await page.goto(pathToFileURL(path.join(source, "showcase.html")).href);
    await page.getByRole("heading", { name: "從凍結模型產生韌體" }).waitFor();
    await capture(1400);
    await page.getByRole("link", { name: "開啟操作展示" }).click();
    await page.getByRole("heading", { name: "韌體啟動回放" }).waitFor();
    await capture(800);
    const playback = page.getByRole("button", { name: "播放" });
    await playback.click();
    for (const position of [30, 125, 230, 330]) {
      await page.waitForFunction((minimum) => Number(document.getElementById("position").value) >= minimum, position);
      await capture(400);
    }
    await page.getByRole("button", { name: "暫停" }).click();
    const events = page.locator("#milestones .event");
    for (const index of [0, 1, 2, 3, 4]) {
      await events.nth(index).click();
      controls.push({ time: await page.locator("#clock").textContent(), status: await page.locator("#debug").textContent() });
      await capture(900);
    }
    assert.equal(controls[0].time, "49.820 ms");
    assert.equal(controls[4].status, "0x1205");
    await page.getByRole("button", { name: "事件放大" }).click();
    await capture(1400);
    assert.deepEqual(errors, []);
    const file = path.join(folder, "operation.webp");
    const encodedFrames = JSON.stringify(frames);
    const encoder = `from PIL import Image
from io import BytesIO
import base64, json, sys
items = json.load(sys.stdin)
images = [Image.open(BytesIO(base64.b64decode(item['png']))).convert('RGB') for item in items]
images[0].save(sys.argv[1], save_all=True, append_images=images[1:], duration=[item['duration'] for item in items], loop=0, quality=84, method=6)
with Image.open(sys.argv[1]) as result:
    assert result.is_animated and result.n_frames == len(images) and result.size == (1200, 800)
`;
    execFileSync("python", ["-c", encoder, file], { input: encodedFrames });
    const imageHash = createHash("sha256").update(await fs.readFile(file)).digest("hex");
    const inputs = {};
    for (const name of ["showcase.html", "index.html", "studio.js", "evidence.js", "style.css"]) {
      inputs[name] = createHash("sha256").update(await fs.readFile(path.join(source, name))).digest("hex");
    }
    const receipt = { run_id: run, exit: 0, source: "Screenshots captured from the offline FaultStudio UI",
      browser: browser.version(), frames: frames.length, duration_ms: frames.reduce((total, frame) => total + frame.duration, 0),
      milestones: controls, input_hashes: inputs, files_sha256: { "operation.webp": imageHash } };
    await fs.writeFile(path.join(folder, "receipt.json"), JSON.stringify(receipt, null, 2) + "\n");
    console.log(run);
  } finally {
    await browser.close();
  }
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
