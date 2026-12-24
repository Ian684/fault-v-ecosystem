"use strict";
// Chromium check of the online demo (packages/fault-studio/build_site.py): the browser alone runs the chip's program, the time bound
// and the proof. Its answers must be those of the model reference and of the board record, computed here outside the browser.
// The page loads Pyodide from its CDN, so this check needs the network.
// With PUBLIC_URL it checks the published site instead, whose files must be those of this checkout.
// Usage: node tests/run_studio_site.cjs PYTHON BROWSER [PUBLIC_URL]

const assert = require("node:assert/strict");
const { execFileSync } = require("node:child_process");
const { createHash, randomBytes } = require("node:crypto");
const fs = require("node:fs/promises");
const http = require("node:http");
const os = require("node:os");
const path = require("node:path");

const root = path.resolve(__dirname, "..");
const { chromium } = require(path.join(root, ".tooling/studio-browser/node_modules/playwright-core"));
const [python, executablePath, publicUrl] = process.argv.slice(2);
const hash = (bytes) => createHash("sha256").update(bytes).digest("hex");
const TYPES = { ".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8", ".zip": "application/zip" };

const REFERENCE = `
import json, sys
sys.path[:0] = [".", "packages/fault-cc", "packages/fault-nn", "packages/fault-sim"]
import native, stream_v2
folder, asked = "evidence/" + sys.argv[1] + "/", json.load(sys.stdin)
report = json.load(open(folder + "report.json"))
ir = native.parse(json.load(open(folder + "network.json")), report["import"]["onnx_sha256"])
print(json.dumps([[best for _, best, *_ in stream_v2.stream(ir, samples, report["hop"])] for samples in asked]))
`;

const MEMBERS = "import sys, json, zipfile; z = zipfile.ZipFile(sys.argv[1]); print(json.dumps({n: z.read(n).hex() for n in z.namelist()}))";

async function published(site, scratch) {                  // the packed bytes depend on the zlib of the host, so a zip is compared by its members
  const members = (file) => JSON.parse(execFileSync(python, ["-I", "-B", "-c", MEMBERS, file], { encoding: "utf8", maxBuffer: 1 << 28 }));
  const lines = (bytes) => bytes.toString("utf8").replaceAll("\r\n", "\n");
  const hashes = {};
  for (const name of await fs.readdir(site)) {
    const reply = await fetch(new URL(name, publicUrl), { cache: "no-store" });
    assert.equal(reply.status, 200, name);
    const bytes = Buffer.from(await reply.arrayBuffer());
    const wanted = path.join(site, name);
    if (name.endsWith(".zip")) {
      const file = path.join(scratch, name);
      await fs.writeFile(file, bytes);
      assert.deepEqual(members(file), members(wanted), name);
    } else assert.equal(lines(bytes), lines(await fs.readFile(wanted)), name);
    hashes[name] = hash(bytes);
  }
  return hashes;
}

async function main() {
  const stamp = new Date().toISOString().replace(/[-:]/g, "").replace(/\.\d{3}Z$/, "Z");
  const id = `k6-studio-site-${stamp}-${randomBytes(4).toString("hex")}`;
  const output = path.join(root, "evidence", id);
  const scratch = await fs.mkdtemp(path.join(os.tmpdir(), "studio-site-"));
  const site = path.join(scratch, "site");
  await fs.mkdir(output);
  const receipt = { run_id: id, exit: 1, evidence_level: "HOST_TESTS", verified: [], site_sha256: {}, files_sha256: {} };
  let browser, server;
  try {
    execFileSync(python, ["-B", "packages/fault-studio/build_site.py", site], { cwd: root });
    for (const name of await fs.readdir(site)) receipt.site_sha256[name] = hash(await fs.readFile(path.join(site, name)));
    receipt.site_sha256["tests/run_studio_site.cjs"] = hash(await fs.readFile(__filename));
    if (publicUrl) {
      receipt.public_url = publicUrl;
      receipt.public_sha256 = await published(site, scratch);
      receipt.verified.push("the published files are those of this checkout");
    }
    server = http.createServer(async (request, reply) => {
      const name = request.url === "/" ? "index.html" : request.url.slice(1);
      try {
        if (!/^[a-z-]+\.[a-z]+$/.test(name)) throw new Error();
        const body = await fs.readFile(path.join(site, name));
        reply.writeHead(200, { "Content-Type": TYPES[path.extname(name)], "Content-Length": body.length });
        reply.end(request.method === "HEAD" ? undefined : body);
      } catch {
        reply.writeHead(404).end();
      }
    });
    await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
    browser = await chromium.launch({ executablePath });
    receipt.browser = `Playwright Chromium ${browser.version()}`;
    const page = await browser.newPage({ viewport: { width: 1280, height: 1000 } });
    page.setDefaultTimeout(120000);
    const errors = [];
    page.on("pageerror", (error) => errors.push(String(error)));
    const begin = Date.now();
    await page.goto(publicUrl ?? `http://127.0.0.1:${server.address().port}/`);
    const done = () => page.waitForFunction(() => !document.getElementById("run-machine").disabled);
    const ended = async () => {
      await page.waitForFunction(() => document.getElementById("run-machine").disabled || !document.getElementById("result").hidden ||
        document.getElementById("status").textContent.startsWith("沒有完成"));
      await done();
      const problem = await page.locator("#status").innerText();
      assert.ok(await page.locator("#progress").isHidden(), problem);
    };
    await ended();
    receipt.seconds_to_the_first_answer = (Date.now() - begin) / 1000;
    const seen = () => page.evaluate(() => ({ time: report.time, proof: report.proof, replay: report.replay }));
    const first = await seen();
    const { BOARD_RUN: run } = JSON.parse(execFileSync(python, ["-B", "-c",
      "import sys, json; sys.path.insert(0, 'packages/fault-studio'); import build_site; print(json.dumps({'BOARD_RUN': build_site.BOARD_RUN}))"],
      { cwd: root, encoding: "utf8" }));
    const recorded = JSON.parse(await fs.readFile(path.join(root, "evidence", run, "report.json"), "utf8"));
    assert.deepEqual(first.time, recorded.time);
    assert.deepEqual(first.proof, recorded.proof);
    assert.equal(await page.locator("#verdict").innerText(), "可以上晶片。");
    receipt.verified.push("the browser computes the time bound and the proof of the recorded run");
    await page.screenshot({ path: path.join(output, "first.png"), fullPage: true });

    const replays = [first.replay];
    for (const [kind, strength, turns] of [["inner_race", "0.6", "26"], ["normal", null, "40"], ["outer_race", "0.1", "20"]]) {
      await page.getByLabel("軸承狀態").selectOption(kind);
      if (strength) await page.locator("#strength").fill(strength);
      else assert.ok(await page.locator("#strength").isDisabled());
      await page.locator("#turns").fill(turns);
      const start = Date.now();
      await page.getByRole("button", { name: "產生訊號並執行" }).click();
      await ended();
      receipt.seconds_for_a_new_signal = Math.max(receipt.seconds_for_a_new_signal ?? 0, (Date.now() - start) / 1000);
      replays.push((await seen()).replay);
    }
    const wanted = JSON.parse(execFileSync(python, ["-B", "-c", REFERENCE, run], { cwd: root, encoding: "utf8",
      input: JSON.stringify(replays.map((replay) => replay.samples)) }));
    assert.deepEqual(replays.map((replay) => replay.hops.map((hop) => hop.class)), wanted);
    assert.equal(new Set(replays.map((replay) => hash(JSON.stringify(replay.samples)))).size, replays.length);
    for (const { hops } of replays) assert.ok(hops.slice(1).every((hop) => hop.cycles <= first.time.longest_cycles.hop));
    receipt.answers = wanted.flat().length;
    receipt.correct_windows = replays.map((replay) => `${replay.correct} / ${replay.windows.length}`);
    receipt.verified.push("every answer for four new signals is the one of the model reference, and none takes longer than the bound");

    await page.setViewportSize({ width: 390, height: 844 });
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth));
    await page.screenshot({ path: path.join(output, "phone.png"), fullPage: true });
    receipt.verified.push("no sideways scrolling on a phone");
    assert.deepEqual(errors, []);
    receipt.exit = 0;
  } catch (error) {
    receipt.error = String(error).slice(0, 2000);
    process.exitCode = 1;
  } finally {
    if (browser) await browser.close();
    if (server) server.close();
    await fs.rm(scratch, { recursive: true, force: true });
    for (const name of await fs.readdir(output)) receipt.files_sha256[name] = hash(await fs.readFile(path.join(output, name)));
    await fs.writeFile(path.join(output, "receipt.json"), JSON.stringify(receipt, null, 2) + "\n");
    console.log(JSON.stringify({ ...receipt, site_sha256: undefined, files_sha256: undefined }, null, 1));
  }
}

main();
