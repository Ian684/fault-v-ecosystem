"use strict";
// Usage: node tests/run_studio_g10b.cjs PYTHON PLAYWRIGHT_CORE CHROMIUM
// Checks the Studio G10b (PTB-XL ECG) panel: every shown value is recomputed here from the four pinned audit
// receipts, and modified receipts or inconsistent receipts are rejected by the service.

const assert = require("node:assert/strict");
const { execFileSync, spawn } = require("node:child_process");
const { createHash, randomBytes } = require("node:crypto");
const { once } = require("node:events");
const fs = require("node:fs/promises");
const path = require("node:path");
const { createInterface } = require("node:readline");

const root = path.resolve(__dirname, "..");
const [python, playwright, executablePath] = process.argv.slice(2);
const runs = {
  sim: "k5-g10b-audit-20261221T111136Z-1d95988b",
  accuracy: "k5-g10b-accuracy-20261221T123512Z-29503649",
  board: "k8-g10b-board-audit-20261221T130748Z-0c4e47f1",
  overhead: "k8-lab11-overhead-audit-20261221T141803Z-cf7cb45b",
};
const server = "packages/fault-studio/serve.py";
const hash = (bytes) => createHash("sha256").update(bytes).digest("hex");

// Disposable copies only. Each edit must be rejected; the last case keeps every digest valid but makes the board
// pair disagree with the SIM pair, or one confusion matrix disagree with its accuracy.
const negativeControl = `
import json
from hashlib import sha256
from pathlib import Path
from shutil import copytree
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, "packages/fault-studio")
import serve

with TemporaryDirectory(dir=sys.argv[1]) as scratch:
    source = serve.ROOT / "evidence"
    serve.ROOT = Path(scratch)
    destination = serve.ROOT / "evidence"
    for run in sys.argv[2:]:
        copytree(source / run, destination / run)
    serve.g10b_report()
    rejections = {}
    targets = [(run, "receipt.json", part) for part, (run, _) in serve.G10B.items()]
    targets.append((serve.G10B["sim"][0], "summary.json", "sim summary.json"))
    for run, name, label in targets:
        copy = destination / run / name
        original = copy.read_bytes()
        copy.write_bytes(original + b" ")
        try:
            serve.g10b_report()
        except ValueError as error:
            rejections[label] = str(error)
        finally:
            copy.write_bytes(original)
    run = serve.G10B["board"][0]
    copy = destination / run / "receipt.json"
    board = json.loads(copy.read_bytes())
    board["pair_B7_over_B10_board"]["median"] = 0.85
    raw = json.dumps(board).encode()
    copy.write_bytes(raw)
    serve.G10B = {**serve.G10B, "board": (run, sha256(raw).hexdigest())}
    try:
        serve.g10b_report()
    except ValueError as error:
        rejections["valid receipts that disagree"] = str(error)
    serve.G10B = {**serve.G10B, "board": (run, sha256((source / run / "receipt.json").read_bytes()).hexdigest())}
    copy.write_bytes((source / run / "receipt.json").read_bytes())
    run = serve.G10B["accuracy"][0]
    copy = destination / run / "receipt.json"
    accuracy = json.loads(copy.read_bytes())
    matrix = accuracy["models"]["ecg5_gap"]["confusion_matrix"]
    matrix[0][0], matrix[0][1] = matrix[0][0] - 1, matrix[0][1] + 1
    raw = json.dumps(accuracy).encode()
    copy.write_bytes(raw)
    serve.G10B = {**serve.G10B, "accuracy": (run, sha256(raw).hexdigest())}
    try:
        serve.g10b_report()
    except ValueError as error:
        rejections["matrix that disagrees with its accuracy"] = str(error)
    print(json.dumps(rejections))
`;

async function main() {
  const { chromium } = require(path.resolve(playwright));
  const timestamp = new Date().toISOString().replace(/[-:]/g, "").replace(/\.\d{3}Z$/, "Z");
  const id = "k6-studio-g10b-" + timestamp + "-" + randomBytes(4).toString("hex");
  const folder = path.join(root, "evidence", id);
  await fs.mkdir(folder);
  const receipt = { run_id: id, exit: 1, evidence_level: "HOST_TESTS", audits: runs, command: process.argv,
    software_sha256: {}, audit_receipts_sha256: {}, files_sha256: {} };
  const writeJson = (name, value) => fs.writeFile(path.join(folder, name), JSON.stringify(value, null, 2) + "\n");
  let child, browser;
  let log = "";
  try {
    for (const name of [server, "packages/fault-studio/dist/index.html", "packages/fault-studio/dist/report.js",
      "packages/fault-studio/dist/style.css", "tests/run_studio_g10b.cjs"]) {
      receipt.software_sha256[name] = hash(await fs.readFile(path.join(root, name)));
    }
    const src = {};
    for (const [part, run] of Object.entries(runs)) {
      const bytes = await fs.readFile(path.join(root, "evidence", run, "receipt.json"));
      receipt.audit_receipts_sha256[part] = hash(bytes);
      src[part] = JSON.parse(bytes);
      assert.equal(src[part].exit, 0);
    }
    const rejections = JSON.parse(execFileSync(python, ["-B", "-c", negativeControl, folder, ...Object.values(runs)],
      { cwd: root, encoding: "utf8" }));
    const mismatch = "artifact digest mismatch";
    assert.deepEqual(rejections, { sim: mismatch, accuracy: mismatch, board: mismatch, overhead: mismatch,
      "sim summary.json": mismatch, "valid receipts that disagree": "G10b results disagree across the audit receipts",
      "matrix that disagrees with its accuracy": "G10b confusion matrix disagrees with its accuracy" });
    await writeJson("rejections.json", rejections);

    child = spawn(python, ["-B", server, "--port", "0"], { cwd: root, stdio: ["ignore", "pipe", "pipe"] });
    const stopped = once(child, "close");
    child.stderr.on("data", (data) => { log += data; });
    const lines = createInterface({ input: child.stdout });
    const [url] = await Promise.race([once(lines, "line"), stopped]);
    assert.match(String(url), /^http:\/\/127\.0\.0\.1:\d+\/$/, log);
    browser = await chromium.launch({ executablePath });
    receipt.browser = `Playwright Chromium ${browser.version()} (${executablePath})`;
    const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
    const errors = [];
    page.on("pageerror", (error) => errors.push(String(error)));
    await page.goto(url);
    const response = page.waitForResponse(new URL("api/scenario-d", url).href);
    await page.locator("#load-scenario-d").click();
    const report = await (await response).json();
    await page.getByRole("status").filter({ hasText: "情境 D 收據核對通過" }).waitFor();
    const read = (suffix) => page.locator("#scenario-d-g10b-" + suffix).innerText();
    const verdict = { SUPPORTED: "支持", NOT_SUPPORTED: "不支持", INDETERMINATE: "未定" };
    const f4 = (v) => Number(v).toFixed(4);
    const pct = (v) => (100 * v).toFixed(2) + "%";
    const { sim, accuracy: acc, board, overhead } = src;

    assert.equal(await read("source"), `硬體提交 ${sim.hardware_commit}（SIM）與 ${board.upstream_commit}（上板工具）· ` +
      `${sim.records} 筆紀錄全部 OK · ${sim.registered_units.length} 位配對病人 · ecg5_flat · hop 32`);
    assert.deepEqual(sim.status_counts, { OK: sim.records });
    const flat = acc.models.ecg5_flat;
    assert.equal(await read("accuracy"), `${acc.dataset.version} fold 10：${acc.records} 筆、${acc.patients} 位病人、` +
      `${flat.windows} 個窗口 · 五類（${acc.classes.join("、")}）· INT8 準確率 ${pct(flat.int8_acc)}` +
      `（病人 bootstrap 95% 信賴區間 ${flat.int8_acc_ci95_patient_bootstrap.map(pct).join(" 至 ")}）· macro-F1 ${flat.int8_macro_f1.toFixed(4)}`);
    const lowest = [];
    for (const [name, model] of Object.entries(acc.models)) {
      const matrix = model.confusion_matrix;
      const table = page.locator(`#scenario-d-g10b-confusion-${name}`);
      assert.deepEqual(await page.locator(`#scenario-d-g10b-confusion-${name}-head th`).allTextContents(),
        ["實際＼預測", ...acc.classes, "召回率"]);
      const recalls = matrix.map((row, i) => row[i] / row.reduce((a, c) => a + c, 0));
      assert.deepEqual(await table.locator(":is(th, td)").allTextContents(),
        matrix.flatMap((row, i) => [acc.classes[i], ...row.map(String), pct(recalls[i])]));
      const shown = (await table.locator("td").allTextContents()).filter((_, i) => i % 6 < 5).map(Number);
      assert.equal(shown.reduce((a, c) => a + c, 0), model.windows);
      assert.equal(shown.filter((_, i) => i % 6 === 0).reduce((a, c) => a + c, 0) / model.windows, model.int8_acc);
      const worst = recalls.indexOf(Math.min(...recalls));
      lowest.push(`${name} 是 ${acc.classes[worst]}（${matrix[worst].reduce((a, c) => a + c, 0)} 個窗口答對 ${matrix[worst][worst]} 個）`);
    }
    assert.equal(await read("recall"), `列是標註類別，欄是預測類別，單位為窗口。召回率最低的類別：${lowest.join("，")}。整體準確率看不出這個弱點。`);
    const expectedRows = [];
    for (const [rule, key] of [["G10b-R", "G10b-R_B6_over_B10"], ["G10b-J", "G10b-J_B7_over_B10"]]) {
      const pair = sim.primary[key];
      expectedRows.push(`${rule} ${pair.key[0]}／${pair.key[1]}`, verdict[sim.verdicts[rule]], f4(pair.median),
        pair.ci95.map(f4).join(" 至 "));
    }
    assert.deepEqual(await page.locator("#scenario-d-g10b-rows :is(th, td)").allTextContents(), expectedRows);
    const b = board.bundles;
    assert.equal(await read("board"), `實板（PYNQ-Z2 K4_50，${b.B10.fclk0_mhz} MHz）· B10、B7、B6 各 ` +
      `${b.B10.hops_exact}、${b.B7.hops_exact}、${b.B6.hops_exact} 個 hop 全部正確 · B10、B7 實板 L2 與 SIM 相同 ` +
      `${b.B10.sim_l2_equal}、${b.B7.sim_l2_equal} 個 hop · B7／B10 實板中位數 ${f4(board.pair_B7_over_B10_board.median)}，` +
      `${verdict[board.pair_B7_over_B10_board.verdict]}`);
    const x = board.g10b_x;
    assert.equal(await read("x"), `G10b-X 實板正確性：fold 10 全部 ${x.records} 筆、${x.hops_checked} 個 hop、` +
      `${x.distinct_full_windows} 個完整窗口 · 類別不一致 ${x.class_mismatches}、logit 不一致 ${x.logit_mismatches} · ${verdict[x.verdict]}`);
    const o = overhead.counts;
    assert.equal(await read("overhead"), `LAB11 開銷紀錄：心電圖 ${o.ecg.ok_with_overhead} 格、${o.ecg.hops} 個 hop 與語音補充 ` +
      `${o.speech.ok_with_overhead} 格都有逐作業 L1、各記憶體區讀寫量與堆疊高峰，報告的 ${overhead.report_values_compared} 個數字重算一致`);
    assert.match(await read("limits"), /G10b-J 不成立是事先登記的負面結果/);
    const sources = await page.locator("#scenario-d-sources").innerText();
    for (const run of Object.values(runs)) assert.ok(sources.includes(run));
    assert.deepEqual(errors, []);
    await page.locator("#scenario-d-g10b").screenshot({ path: path.join(folder, "g10b.png") });
    await writeJson("scenario-d-g10b.json", report.g10b);

    // The panel renders whatever verdict the service returns, including an indeterminate one.
    await page.route("**/api/scenario-d", (route) => route.fulfill({ json: { ...report, g10b: { ...report.g10b,
      board: { ...report.g10b.board, pair: { ...report.g10b.board.pair, verdict: "INDETERMINATE" } } } } }));
    await page.locator("#load-scenario-d").click();
    await page.locator("#scenario-d-g10b-board").filter({ hasText: "未定" }).waitFor();
    assert.deepEqual(errors, []);
    receipt.checked = [
      "Rendered G10b identity, record and unit counts, G10b-R/J verdicts and statistics from the pinned SIM audit",
      "Rendered fold-10 INT8 accuracy, CI and macro-F1 from the accuracy audit",
      "Rendered both 5x5 confusion matrices; the shown counts sum to the windows and give the receipt's accuracy",
      "Rendered the board pair, paired hops and G10b-X coverage and mismatch counts from the board audit",
      "Rendered the LAB11 overhead coverage from the overhead audit",
      "Service rejected each modified receipt, a modified SIM summary, and valid receipts that disagree",
      "Rendered an indeterminate board verdict from a test response"];
    receipt.exit = 0;
  } catch (error) {
    receipt.error = String(error);
    throw error;
  } finally {
    if (browser) await browser.close();
    if (child && child.exitCode === null && child.signalCode === null) {
      const stopped = once(child, "close");
      child.kill();
      await stopped;
    }
    await fs.writeFile(path.join(folder, "service.log"), log);
    for (const name of await fs.readdir(folder)) {
      receipt.files_sha256[name] = hash(await fs.readFile(path.join(folder, name)));
    }
    await writeJson("receipt.json", receipt);
    console.log(id);
  }
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
