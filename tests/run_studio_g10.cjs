"use strict";
// Usage: node tests/run_studio_g10.cjs PYTHON PLAYWRIGHT_CORE CHROMIUM

const assert = require("node:assert/strict");
const { execFileSync, spawn } = require("node:child_process");
const { createHash, randomBytes } = require("node:crypto");
const { once } = require("node:events");
const fs = require("node:fs/promises");
const path = require("node:path");
const { createInterface } = require("node:readline");

const root = path.resolve(__dirname, "..");
const [python, playwright, executablePath] = process.argv.slice(2);
const audit = "k5-g10-audit-20261212T062506Z-794d17ec";
const boardAudit = "k8-g10-board-audit-20261212T145559Z-e9875c7f";
const server = "packages/fault-studio/serve.py";
const hash = (bytes) => createHash("sha256").update(bytes).digest("hex");

// Patch only the evidence root in a separate Python process. All edits stay in disposable copies.
const negativeControl = `
import json
from hashlib import sha256
from pathlib import Path
from shutil import copytree, move
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, "packages/fault-studio")
import serve

with TemporaryDirectory(dir=sys.argv[1]) as scratch:
    source = serve.ROOT / "evidence"
    serve.ROOT = Path(scratch)
    destination = serve.ROOT / "evidence"
    for run in sys.argv[2:] + [run for run, _ in serve.G10B.values()]:
        copytree(source / run, destination / run)
    serve.scenario_d_report()
    rejections = {}
    targets = [(sys.argv[-2], name, name) for name in ("receipt.json", "summary.json", "pairs.json")]
    targets += [(sys.argv[-1], name, "board " + name) for name in ("receipt.json", "audit.json")]
    for run, name, label in targets:
        copy = destination / run / name
        original = copy.read_bytes()
        copy.write_bytes(original + b" ")
        try:
            serve.scenario_d_report()
        except ValueError as error:
            rejections[label] = str(error)
        finally:
            copy.write_bytes(original)

    old_run = sys.argv[-2]
    new_run = old_run + "-different-run"
    move(destination / old_run, destination / new_run)
    copy = destination / new_run / "receipt.json"
    sim = json.loads(copy.read_bytes())
    sim["run_id"] = new_run
    raw = json.dumps(sim).encode()
    copy.write_bytes(raw)
    serve.G10_SIM = (new_run, sha256(raw).hexdigest())
    try:
        serve.scenario_d_report()
    except ValueError as error:
        rejections["valid receipts with different SIM sources"] = str(error)
    print(json.dumps(rejections))
`;

async function main() {
  const { chromium } = require(path.resolve(playwright));
  const timestamp = new Date().toISOString().replace(/[-:]/g, "").replace(/\.\d{3}Z$/, "Z");
  const id = "k6-studio-g10-" + timestamp + "-" + randomBytes(4).toString("hex");
  const folder = path.join(root, "evidence", id);
  await fs.mkdir(folder);
  const receipt = { run_id: id, exit: 1, evidence_level: "HOST_TESTS", audit, command: process.argv,
    software_sha256: {}, files_sha256: {} };
  const writeJson = (name, value) => fs.writeFile(path.join(folder, name), JSON.stringify(value, null, 2) + "\n");
  let child, browser;
  let log = "";
  try {
    for (const name of [server, "packages/fault-studio/dist/index.html", "packages/fault-studio/dist/report.js",
      "packages/fault-studio/dist/style.css", "tests/run_studio_g10.cjs"]) {
      receipt.software_sha256[name] = hash(await fs.readFile(path.join(root, name)));
    }
    const readAudit = (name) => fs.readFile(path.join(root, "evidence", audit, name));
    const sourceBytes = await readAudit("receipt.json");
    const source = JSON.parse(sourceBytes);
    receipt.audit_receipt_sha256 = hash(sourceBytes);
    const summaryBytes = await readAudit("summary.json");
    const pairBytes = await readAudit("pairs.json");
    assert.equal(hash(summaryBytes), source.files_sha256["summary.json"]);
    assert.equal(hash(pairBytes), source.files_sha256["pairs.json"]);
    const summary = JSON.parse(summaryBytes);
    const pairs = JSON.parse(pairBytes);
    const verdict = { SUPPORTED: "支持", NOT_SUPPORTED: "不支持" };
    const policy = "k8-g6-policy-audit-20261207T090757Z-cf0975cf";
    const fpga = "k8-g7-dse-audit-20261207T090349Z-628db0de";
    const rejections = JSON.parse(execFileSync(python, ["-B", "-c", negativeControl, folder,
      policy, fpga, audit, boardAudit], { cwd: root, encoding: "utf8" }));
    const mismatch = "artifact digest mismatch";
    assert.deepEqual(rejections, { "receipt.json": mismatch, "summary.json": mismatch, "pairs.json": mismatch,
      "board receipt.json": mismatch, "board audit.json": mismatch,
      "valid receipts with different SIM sources": "Scenario D G10 board SIM source differs from the loaded SIM audit" });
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
    const read = (suffix) => page.locator("#scenario-d-g10-" + suffix).innerText();
    assert.equal(await read("source"), `硬體提交 ${source.hardware_commit} · ${source.evidence_level} 模擬 · 主語音格另有實板量測`);
    const boardBytes = await fs.readFile(path.join(root, "evidence", boardAudit, "receipt.json"));
    receipt.board_audit_receipt_sha256 = hash(boardBytes);
    const board = JSON.parse(boardBytes);
    const boardView = report.g10_board;
    assert.equal(boardView.build, "K4_50");
    assert.deepEqual(boardView.cell, { model: "kws10_primary_flat", hop: 256 });
    assert.equal(boardView.bit_sha256, board.bit_sha256);
    const c = board.configs;
    const f4 = (v) => v.toFixed(4);
    assert.equal(board.exit, 0);
    assert.equal(await read("board"), `實板（${board.board} ${boardView.build}，${boardView.cell.model}，hop ${boardView.cell.hop}，硬體提交 ${board.upstream_commit}）· B10、B7、B6 各 ` +
      `${c.B10.hops_exact}、${c.B7.hops_exact}、${c.B6.hops_exact} 個 hop 全部正確 · B10、B7 實板 L2 與 SIM 相同 ` +
      `${c.B10.sim_l2_equal}、${c.B7.sim_l2_equal} 個 hop · B7／B10 中位數 ${f4(board.pair_B7_over_B10.median)}` +
      `（95% 信賴區間 ${board.pair_B7_over_B10.ci95.map(f4).join(" 至 ")}），R03 ${verdict[board.r03_on_board]} · ` +
      `B6 的 L2 受主機餵資料限制，只檢查正確性`);
    const statuses = Object.entries(source.status_counts).map(([name, count]) => `${name} ${count}`).join(" · ");
    assert.equal(await read("counts"), `共 ${source.records} 筆紀錄 · ${statuses}`);
    assert.equal(await read("pairs"), `核對 ${source.pairs_checked} 組配對比較。${source.pairs_with_numeric_median} 組的中位數與信賴區間完全一致，${source.pairs_checked - source.pairs_with_numeric_median} 組無數值。`);
    assert.equal(pairs.length, source.pairs_checked);
    assert.equal(pairs.filter((pair) => "median" in pair).length, source.pairs_with_numeric_median);
    const expectedRows = [];
    for (const id of ["R01", "R02", "R03", "R04", "R05"]) {
      const label = verdict[source.verdicts[id]];
      if (id === "R04") {
        const utilization = verdict[source.verdicts.R04_utilization];
        const pareto = verdict[source.verdicts.R04_pareto];
        expectedRows.push("R04 利用率與 Pareto", `${label}（利用率${utilization}，Pareto ${pareto}）`,
          source.primary.R04_fed_utilization.toFixed(4), "未提供");
      } else {
        const { base, cand, model, hop, metric, median, ci95, n_ok } = summary.rows[id].pair;
        const pair = pairs.find(({ key }) => JSON.stringify(key) === JSON.stringify([base, cand, model, hop, metric]));
        assert.deepEqual([pair.median, pair.ci95], [median, ci95]);
        expectedRows.push(`${id} ${base}／${cand}`, label, median.toFixed(4), ci95.map((bound) => bound.toFixed(4)).join(" 至 "));
        if (id === "R01") assert.equal(await read("cell"), `主語音組 ${model} · hop ${hop} · ${n_ok} 位配對說話者 · L2 週期比`);
      }
    }
    assert.deepEqual(await page.locator("#scenario-d-g10-rows :is(th, td)").allTextContents(), expectedRows);
    const { B6, B10 } = source.primary.R05_mac_median_per_hop;
    assert.equal(await read("mac"), `R05 每個 hop 的 MAC 次數中位數 · B6 ${B6} · B10 ${B10}`);
    assert.match(await read("limits"), /B8／B9 通過憑證的 hop 只比對類別/);
    assert.ok((await page.locator("#scenario-d-sources").innerText()).includes(audit));
    assert.ok((await page.locator("#scenario-d-sources").innerText()).includes(boardAudit));
    assert.deepEqual(errors, []);
    await page.locator("#scenario-d-g10").screenshot({ path: path.join(folder, "g10.png") });
    await page.locator("#scenario-d-result").screenshot({ path: path.join(folder, "scenario-d.png") });
    await writeJson("scenario-d.json", report);

    await page.route("**/api/scenario-d", (route) => route.fulfill({ json: { ...report,
      g10_board: { ...boardView, build: "fixture-build", cell: { model: "fixture-model", hop: 128 }, r03: "INDETERMINATE" } } }));
    await page.locator("#load-scenario-d").click();
    await page.locator("#scenario-d-g10-board").filter({ hasText: "R03 未定" }).waitFor();
    assert.match(await read("board"), /fixture-build，fixture-model，hop 128/);
    assert.deepEqual(errors, []);
    receipt.checked = ["Rendered G10 identity, record and pair counts, R01–R05 verdicts and statistics and class-only/SIM scope",
      "Rendered the G10 board recompute (hops exact, board L2 equal to SIM, B7/B10 pair, R03) from its pinned receipt",
      "Rendered an indeterminate R03 and the board build and cell from a test response",
      "Scenario D rejected modified inputs and individually valid receipts with different SIM run IDs"];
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
