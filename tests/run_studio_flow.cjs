"use strict";
// Chromium check of flow.html: the example and uploaded networks through the real compiler, answers that say no, refused
// requests, and with an open board session (FV_BOARD_RELAY) the run on the PYNQ-Z2.
// Usage: node tests/run_studio_flow.cjs SERVICE_PYTHON COMPILER_PYTHON BROWSER

const assert = require("node:assert/strict");
const { execFileSync, spawn } = require("node:child_process");
const { createHash, randomBytes } = require("node:crypto");
const { once } = require("node:events");
const fs = require("node:fs/promises");
const os = require("node:os");
const path = require("node:path");
const { createInterface } = require("node:readline");

const root = path.resolve(__dirname, "..");
const { chromium } = require(path.join(root, ".tooling/studio-browser/node_modules/playwright-core"));
const [servicePython, compilerPython, executablePath] = process.argv.slice(2);
const hash = (bytes) => createHash("sha256").update(bytes).digest("hex");
const example = path.join(root, "examples/bearing-alarm");
const board = Boolean(process.env.FV_BOARD_RELAY);

// A network whose weights need more memory than the chip has, and example windows for it without labels.
const LARGE = `
import sys, numpy as np, onnx
from onnx import TensorProto, helper, numpy_helper
rng = np.random.default_rng(1)
def weight(name, *shape): return numpy_helper.from_array(rng.normal(0, 0.1, shape).astype(np.float32), name)
nodes = [helper.make_node("Conv", ["x", "w0"], ["a"], strides=[8], kernel_shape=[8]), helper.make_node("Relu", ["a"], ["b"]),
         helper.make_node("Flatten", ["b"], ["c"]), helper.make_node("Gemm", ["c", "w1", "b1"], ["d"], transB=1),
         helper.make_node("Relu", ["d"], ["e"]), helper.make_node("Gemm", ["e", "w2", "b2"], ["y"], transB=1)]
graph = helper.make_graph(nodes, "large", [helper.make_tensor_value_info("x", TensorProto.FLOAT, [1, 1, 1024])],
                          [helper.make_tensor_value_info("y", TensorProto.FLOAT, [1, 2])],
                          [weight("w0", 8, 1, 8), weight("w1", 32, 1024), weight("b1", 32), weight("w2", 2, 32), weight("b2", 2)])
model = helper.make_model(graph, opset_imports=[helper.make_opsetid("", 13)], ir_version=8)
onnx.save(model, sys.argv[1] + "/large.onnx")
np.save(sys.argv[1] + "/large.npy", rng.normal(0, 1, (12, 1024)).astype(np.float32))
`;

async function main() {
  const stamp = new Date().toISOString().replace(/[-:]/g, "").replace(/\.\d{3}Z$/, "Z");
  const id = `k6-studio-flow-${stamp}-${randomBytes(4).toString("hex")}`;
  const output = path.join(root, "evidence", id);
  const scratch = await fs.mkdtemp(path.join(os.tmpdir(), "studio-flow-"));
  await fs.mkdir(output);
  const receipt = { run_id: id, exit: 1, evidence_level: board ? "BOARD_MEASURED" : "HOST_TESTS", board_session: board, verified: [],
    software_sha256: {}, files_sha256: {} };
  let child, browser, log = "";
  try {
    for (const name of ["packages/fault-studio/serve.py", "packages/fault-studio/compiler.py", "packages/fault-studio/dist/flow.html",
      "packages/fault-studio/dist/flow.js", "packages/fault-studio/dist/style.css", "packages/fault-cc/check_v2.py",
      "packages/fault-cc/time_v2.py", "packages/fault-cc/trained_onnx.py", "tests/run_flow_board.py", "tests/run_studio_flow.cjs"]) {
      receipt.software_sha256[name] = hash(await fs.readFile(path.join(root, name)));
    }
    execFileSync(compilerPython, ["-c", LARGE, scratch]);
    await fs.writeFile(path.join(scratch, "text.onnx"), "no network");
    child = spawn(servicePython, ["-B", "packages/fault-studio/serve.py", "--port", "0", "--compiler-python", compilerPython],
      { cwd: root, stdio: ["ignore", "pipe", "pipe"] });
    const stopped = once(child, "close");
    child.stderr.on("data", (data) => { log += data; });
    const [url] = await Promise.race([once(createInterface({ input: child.stdout }), "line"), stopped]);
    assert.match(String(url), /^http:\/\/127\.0\.0\.1:\d+\/$/, log);
    browser = await chromium.launch({ executablePath });
    receipt.browser = `Playwright Chromium ${browser.version()}`;
    const page = await browser.newPage({ viewport: { width: 1280, height: 1000 } });
    page.setDefaultTimeout(90000);
    const errors = [];
    page.on("pageerror", (error) => errors.push(String(error)));
    await page.goto(url + "flow.html");
    const text = (selector) => page.locator(selector).innerText();
    const shown = {};
    const answers = async (name) => {
      await page.locator("#result").waitFor();
      shown[name] = { verdict: await text("#verdict") };
      for (const card of ["fits", "in-time", "same", "proof"]) {
        shown[name][card] = [await text(`#${card} .answer`), await text(`#${card} .secondary-text`)];
      }
      return shown[name];
    };
    const upload = async (model, windows, rate, classes, hop = "") => {
      await page.getByLabel("模型（.onnx").setInputFiles(model);
      await page.getByLabel("範例資料（.npy").setInputFiles(windows);
      await page.getByLabel("感測器每秒樣本數").fill(String(rate));
      await page.getByLabel("類別名稱").fill(classes);
      await page.getByLabel("每幾個樣本回答一次").fill(hop);
      await page.getByRole("button", { name: "檢查這個模型" }).click();
      await page.locator("#result").waitFor({ state: "hidden" });
    };

    await page.getByRole("button", { name: "試這個例子" }).click();
    const first = await answers("example");
    assert.equal(first.verdict, "可以上晶片。");
    assert.deepEqual([first.fits[0], first["in-time"][0], first.proof[0]], ["放得下", "來得及", "每種輸入都一樣"]);
    const report = JSON.parse(await (await page.request.get(new URL(await page.locator("#files a", { hasText: "report.json" })
      .getAttribute("href"), url).href)).text());
    const count = new Intl.NumberFormat("zh-TW").format;
    assert.ok(first.fits[1].includes(count(report.fits.used_bytes)));
    assert.ok(first["in-time"][1].includes(report.time.longest_ms.hop.toPrecision(3) + " ms"));
    assert.equal(first.same[0], `${report.import.comparison.same_class} / ${report.import.comparison.windows} 個判斷相同`);
    assert.match(await text("#replay-text"), new RegExp(`答對 ${report.replay.correct} / ${report.replay.windows.length}。`));
    await page.screenshot({ path: path.join(output, "example.png"), fullPage: true });
    receipt.verified.push("the example: every number on the page is the one of the report");

    await page.getByRole("button", { name: "播放" }).click();
    await page.waitForFunction(() => document.getElementById("moment").textContent === "時間 960 ms" &&
      document.getElementById("play").textContent === "播放");
    receipt.verified.push("the replay runs to its end");

    if (board) {
      await page.getByRole("button", { name: "送上實板" }).click();
      await page.waitForFunction(() => !document.getElementById("run-board").disabled);
      shown.board = await text("#board-status");
      assert.match(shown.board, new RegExp(`^兩次開機，每次 ${report.replay.hops.length} 個答案，每個數字都與模型相同。`));
      await page.screenshot({ path: path.join(output, "board.png"), fullPage: true });
      receipt.verified.push("the image of the example ran on the PYNQ-Z2 from the page");
    } else {
      assert.equal(await page.locator("#run-board").isVisible(), false);
      assert.match(await text("#board-status"), /目前沒有連上實板/);
      receipt.verified.push("without a board session the page says so and offers no run");
    }

    await upload(path.join(example, "network.onnx"), path.join(example, "windows.npz"), 1500000, "好，外，內", "512");
    const slow = await answers("long hop");
    assert.equal(slow["in-time"][0], "來得及");                      // the same sensor, but twice the samples for one answer
    await upload(path.join(example, "network.onnx"), path.join(example, "windows.npz"), 1500000, "好，外，內", "256");
    const slower = await answers("short hop");
    assert.deepEqual([slower["in-time"][0], slower.verdict], ["來不及", "來不及，請縮小模型或增加每次回答的樣本數。"]);
    receipt.verified.push("an uploaded network: the sensor rate and the hop decide whether it is in time");

    await upload(path.join(scratch, "large.onnx"), path.join(scratch, "large.npy"), 16000, "");
    const large = await answers("too large");
    assert.deepEqual([large.fits[0], large.verdict], ["放不下", "放不下，請縮小模型。"]);
    assert.equal(await page.locator("#replay").isVisible() || await page.locator("#board").isVisible(), false);
    receipt.verified.push("a network that is too large gets its size as the answer and no replay");

    for (const [model, windows, classes, reason] of [
      [path.join(scratch, "text.onnx"), path.join(example, "windows.npz"), "", /讀取模型.*not an ONNX file/],
      [path.join(example, "network.onnx"), path.join(scratch, "large.npy"), "a,b", /讀取模型.*the network has 3 outputs/],
    ]) {
      await upload(model, windows, 16000, classes);
      await page.locator("#status").filter({ hasText: reason }).waitFor();
    }
    receipt.verified.push("files that cannot be used are refused with the reason");

    await page.setViewportSize({ width: 390, height: 844 });
    await page.getByRole("button", { name: "試這個例子" }).click();
    await page.locator("#result").waitFor({ state: "hidden" });
    await page.locator("#result").waitFor();
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth));
    await page.screenshot({ path: path.join(output, "phone.png"), fullPage: true });
    receipt.verified.push("no sideways scrolling on a phone");

    const session = await (await page.request.get(url + "api/health")).json();
    const headers = { "X-FaultStudio-Session": session.session_token, "Content-Type": "application/json" };
    const attempts = {};
    const refused = async (name, route, options, status) => {
      attempts[name] = (await page.request.post(url + route, options)).status();
      assert.equal(attempts[name], status, name);
    };
    await refused("no token", "api/flow", { data: "{\"example\": true}" }, 403);
    await refused("other origin", "api/flow", { headers: { ...headers, Origin: "http://evil.example" }, data: "{\"example\": true}" }, 403);
    await refused("no body", "api/flow", { headers }, 400);
    await refused("not JSON", "api/flow", { headers, data: "example" }, 422);
    await refused("a path as suffix", "api/flow", { headers, data: JSON.stringify({ model: "AA==", data: "AA==", suffix: "/../x.npy", sample_rate: 1 }) }, 422);
    await refused("no sample rate", "api/flow", { headers, data: JSON.stringify({ model: "AA==", data: "AA==", suffix: ".npy" }) }, 422);
    await refused("unknown job on the board", "api/flow/" + "0".repeat(32) + "/board", { headers }, 422);
    await refused("body for a build", "api/build/speech", { headers, data: "x" }, 400);
    await fs.writeFile(path.join(output, "rejections.json"), JSON.stringify(attempts, null, 2) + "\n");
    receipt.verified.push(`${Object.keys(attempts).length} requests that must not start a job are refused`);

    await fs.writeFile(path.join(output, "answers.json"), JSON.stringify(shown, null, 2) + "\n");
    assert.deepEqual(errors, []);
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
    await fs.rm(scratch, { recursive: true, force: true });
    for (const name of await fs.readdir(output)) receipt.files_sha256[name] = hash(await fs.readFile(path.join(output, name)));
    await fs.writeFile(path.join(output, "receipt.json"), JSON.stringify(receipt, null, 2) + "\n");
    console.log(JSON.stringify({ exit: receipt.exit, error: receipt.error, verified: receipt.verified }, null, 1));
    console.log(id);
  }
}

main();
