"use strict";
// Chromium check of the FaultStudio 2.0 path: the ACTIVE-target evidence panel with RTL and board results, a 2.0 SDK build + FaultSim
// run whose outputs hash to the RTL-verified oracle, a 2.0 model compile equal to the RTL-verified case, CLI
// parity for that compile, downloadable artifacts, and refusal of unsafe requests.
// Usage: node tests/run_studio_v2.cjs SERVICE_PYTHON COMPILER_PYTHON BROWSER [PORT]

const assert = require("node:assert/strict");
const { execFileSync, spawn } = require("node:child_process");
const fs = require("node:fs/promises");
const path = require("node:path");
const { createHash, randomBytes } = require("node:crypto");
const root = path.resolve(__dirname, "..");
const { chromium } = require(path.join(root, ".tooling/studio-browser/node_modules/playwright-core"));
const [servicePython, compilerPython, browserPath, port = "8773"] = process.argv.slice(2);
const hash = (bytes) => createHash("sha256").update(bytes).digest("hex");
const service = "http://127.0.0.1:" + port + "/";

async function waitForService(child) {
  for (let attempt = 0; attempt < 80; attempt += 1) {
    if (child.exitCode !== null) throw new Error("service exited " + child.exitCode);
    try {
      if ((await fetch(service + "api/health")).ok) return;
    } catch {}
    await new Promise((resolve) => setTimeout(resolve, 250));
  }
  throw new Error("service did not start");
}

async function build(page, value, done) {
  await page.getByLabel("建置項目", { exact: true }).selectOption(value);
  await page.getByRole("button", { name: "編譯並驗證" }).click();
  await page.getByText(done, { exact: false }).waitFor({ timeout: 300000 });
  return page.locator("#build-result").innerText();
}

async function lastJob(page, authorized, model) {
  // The UI polls /api/builds/<id>; read the same job record the page rendered.
  const ids = await page.evaluate(() => [...document.querySelectorAll("#build-links a")].map((a) => a.href));
  const prefix = ids[0].split("/").slice(0, -1).join("/");
  const job = await (await page.request.get(prefix)).json();
  assert.equal(job.model, model);
  return { job, prefix, links: ids };
}

async function main() {
  const timestamp = new Date().toISOString().replace(/[-:]/g, "").replace(/\.\d{3}Z$/, "Z");
  const id = "k6-studio-v2-" + timestamp + "-" + randomBytes(4).toString("hex");
  const output = path.join(root, "evidence", id);
  const scratch = path.join(root, ".tooling", id);
  await fs.mkdir(output);
  await fs.mkdir(scratch);
  const receipt = { run_id: id, exit: 1, evidence_level: "HOST_TESTS", target: "fv2-pynq-k4_75", verified: [] };
  const child = spawn(servicePython, ["-B", "packages/fault-studio/serve.py", "--port", port,
    "--compiler-python", compilerPython, "--compile-timeout", "300"], { cwd: root, stdio: ["ignore", "pipe", "pipe"] });
  let log = "";
  child.stdout.on("data", (chunk) => { log += chunk; });
  child.stderr.on("data", (chunk) => { log += chunk; });
  const browser = await chromium.launch({ executablePath: browserPath });
  try {
    await waitForService(child);
    const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
    const errors = [];
    page.on("pageerror", (error) => errors.push(String(error)));
    await page.goto(service);
    const session = await (await page.request.get(service + "api/health")).json();
    const authorized = { headers: { "X-FaultStudio-Session": session.session_token } };

    const report = await (await page.request.get(service + "api/v2")).json();
    assert.equal(report.verified, true);
    assert.equal(report.status, "ACTIVE");
    assert.equal(report.evidence_level, "BOARD_MEASURED");
    assert.deepEqual([report.board.passed, report.board.total], [17, 17]);
    receipt.lock_status = report.status;
    const profile = await (await page.request.get(service + "api/v2-profile")).json();
    assert.equal(profile.target, "fv2-pynq-k4_75");
    assert.equal(profile.physical_single_step, false);
    assert.equal(profile.cpi, null);
    assert.equal(profile.mac_active_utilization, null);
    const receiptOf = async (run) => JSON.parse(await fs.readFile(path.join(root, "evidence", run, "receipt.json"), "utf8"));
    const jsonl = async (run, name) => (await fs.readFile(path.join(root, "evidence", run, name + ".jsonl"), "utf8"))
      .split("\n").filter(Boolean).map((line) => JSON.parse(line));
    {
      // Recompute pu3_gap's per-hop cycle intervals from the raw board JSONL, independently of the profiler.
      const boots = (await jsonl(report.board.run, "pu3_gap")).filter((e) => e.event === "boot");
      boots.forEach((boot, index) => {
        const heads = boot.entries.filter((_, i) => i % 5 === 0).map((e) => e[0]);
        const gaps = heads.slice(1).map((t, i) => t - heads[i]).sort((a, b) => a - b);
        const mine = { min: gaps[0], median: gaps[Math.floor(gaps.length / 2)], max: gaps[gaps.length - 1] };
        assert.deepEqual(profile.cases.pu3_gap.boots[index].cycles_per_hop, mine);
      });
      assert.deepEqual(profile.cases.pu3_gap.boots[0].cycles_per_hop, profile.cases.pu3_gap.rtl_boot0.cycles_per_hop);
    }
    receipt.verified.push("2.0 board trace profile API: physical single-step disabled, CPI/MAC not claimed; pu3_gap per-hop OUT_TS intervals recomputed from the raw board JSONL in the test equal the API, and equal the RTL bench's");
    await page.locator("#v2-panel").waitFor({ state: "visible" });
    await page.getByText("fv2-pynq-k4_75 · ACTIVE").waitFor();
    await fs.writeFile(path.join(output, "v2-report.json"), JSON.stringify(report, null, 2) + "\n");
    // Every cell of the panel is recomputed here from the receipts and raw records of the runs that the lock names.
    const targets = JSON.parse(await fs.readFile(path.join(root, "contracts/target.lock.json"), "utf8")).v2_targets;
    const select = page.getByLabel("2.0 目標", { exact: true });
    assert.deepEqual(await select.locator("option").allTextContents(), targets.map((entry) => entry.id));
    const median = (stamps, words) => {
      const heads = stamps.filter((_, i) => i % words === 0);
      const gaps = heads.slice(1).map((t, i) => t - heads[i]).sort((a, b) => a - b);
      return gaps[Math.floor(gaps.length / 2)].toLocaleString("en-US");
    };
    const table = () => page.locator("#v2-cases tr").evaluateAll((list) => list.map((tr) => [...tr.children].map((c) => c.textContent)));
    for (const [entry, cases] of [[targets[1], 20], [targets[0], 17]]) {
      await select.selectOption(entry.id);
      await page.getByText(entry.id + " · ACTIVE").waitFor();
      const runs = await Promise.all(entry.activation.rtl_receipts.map(receiptOf));
      const [sdk, nn, mutations] = ["sdk", "nn", "mutations"].map((kind) => runs.find((r) => r.run_id.startsWith("k7-v2-" + kind + "-2")));
      const board = await receiptOf(entry.activation.board_receipt);
      const onBoard = (name) => board.cases[name].boots.map((boot) => boot.hops_matching_reference ??
        (boot.verdict === "PASS" ? "符合" : "不符")).join(" / ") + "（" + board.cases[name].verdict + "）";
      const wanted = [["SDK 使用者 C", "—", sdk.rtl_boots.map((boot) => boot.matches_oracle ? "符合" : "不符").join(" / "), onBoard("sdk"), "—"]];
      for (const [name, item] of Object.entries(nn.models)) {
        const words = name.startsWith("pu3") ? 5 : 12;
        const rtl = (await fs.readFile(path.join(root, "evidence", nn.run_id, name, "verilator-run.stdout"), "utf8")).split("\n")
          .filter((line) => line.startsWith("V2_OUT 0 ")).map((line) => Number(line.split(" ")[3]));
        const chip = (await jsonl(board.run_id, name)).find((e) => e.event === "boot").entries.map((pair) => pair[0]);
        assert.deepEqual([rtl.length, chip.length], [item.hops * words, item.hops * words]);
        wanted.push([name, item.firmware_variant, item.boots.map((boot) => boot.hops_matching_reference).join(" / ") + " of " + item.hops,
          onBoard(name), median(rtl, words) + " / " + median(chip, words)]);
      }
      for (const name of Object.keys(board.cases)) {
        if (name !== "sdk" && !(name in nn.models)) wanted.push(["FaultOS " + name, "—", "PASS", onBoard(name), "—"]);
      }
      assert.deepEqual(await table(), wanted);
      assert.equal(wanted.length, cases);
      assert.equal(await page.locator("#v2-summary").textContent(), "證據等級 BOARD_MEASURED，實板 " + cases + "/" + cases + " 通過，時脈 " +
        (entry === targets[0] ? "76.9" : "62.5") + " MHz，hardware " + entry.hardware_commit.slice(0, 12));
      await page.getByText("RTL 突變 " + mutations.killed + "/" + Object.keys(mutations.mutants).length + " 被抓到", { exact: false }).waitFor();
      await page.locator("#v2-panel").screenshot({ path: path.join(output, "v2-panel-" + entry.id + ".png") });
    }
    receipt.verified.push("2.0 panel of both locked targets: every cell, 17 and 20 board cases and the median cycles per hop on the RTL and the board, recomputed in the test from receipts and raw records");
    await page.route("**/api/v2/" + targets[1].id, async (route) => {
      await new Promise((resolve) => setTimeout(resolve, 1500));
      await route.fulfill({ status: 422, json: { verified: false } });
    });
    const kept = await table();
    await select.selectOption(targets[1].id);
    await select.selectOption(targets[0].id);
    await page.getByText(targets[0].id + " · ACTIVE").waitFor();
    await page.waitForTimeout(2000);
    assert.deepEqual(await table(), kept);
    await select.selectOption(targets[1].id);
    await page.getByText("收據核對失敗").waitFor();
    assert.deepEqual(await table(), []);
    await page.unroute("**/api/v2/" + targets[1].id);
    receipt.verified.push("a late answer for a target that is no longer selected changes nothing, and receipts that do not verify are reported with an empty table");

    const sourceText = await build(page, "v2-source", "FaultSim 輸出與 RTL 驗證過的 oracle 相同");
    const source = await lastJob(page, authorized, "v2-source");
    assert.equal(source.job.verification_scope, "V2_SDK_FAULTSIM");
    assert.equal(source.job.outputs, 81);
    assert.match(sourceText, /fv2-pynq-k4_75（ACTIVE）/);
    const sdk = JSON.parse(await fs.readFile(path.join(root, "evidence", source.job.rtl_receipt, "receipt.json")));
    assert.equal(source.job.oracle_sha256, sdk.oracle_sha256);
    for (const name of ["load.hex", "faultsim.json"]) {
      const bytes = await (await page.request.get(source.prefix + "/" + name)).body();
      assert.equal(hash(bytes), source.job.artifacts[name]);
    }
    const sim = JSON.parse(await (await page.request.get(source.prefix + "/faultsim.json")).text());
    const words = Buffer.concat(sim.output.map((word) => { const b = Buffer.alloc(4); b.writeUInt32LE(parseInt(word, 16)); return b; }));
    assert.equal(hash(words), sdk.oracle_sha256);
    await fs.writeFile(path.join(output, "v2-source-job.json"), JSON.stringify(source.job, null, 2) + "\n");
    receipt.verified.push("built the 2.0 Zmmul user C from the browser; the downloaded FaultSim outputs hash to the oracle of the RTL-verified SDK receipt");

    const networkText = await build(page, "v2-network", "2.0 模型已編譯，與 RTL 驗證過的版本相同");
    const network = await lastJob(page, authorized, "v2-network");
    assert.equal(network.job.verification_scope, "V2_COMPILE");
    assert.deepEqual(network.job.rtl_hops_matching, [network.job.rtl_hops, network.job.rtl_hops]);
    assert.match(networkText, /pu3_gap/);
    assert.equal(network.job.board.bundle_matches_board_run, true);
    assert.equal(network.job.board.ingest_verdict, "PASS");
    assert.deepEqual(network.job.board.boots.map((b) => b.matches_expected && b.counters_agree), [true, true]);
    assert.match(networkText, /實板紀錄匯入  PASS/);
    receipt.verified.push("from the browser job, the 2.0 board bundle made from this compile equals the bundle the board ran, and the archived board JSONL passes ingest against the RTL bench words (both boots)");
    assert.match(networkText, /對每一種輸入的證明 +PROVEN +· +任何 35 個 hop（2,240 個樣本）/);
    const proof = await (await page.request.get(network.prefix + "/proof.json")).body();
    assert.equal(hash(proof), network.job.artifacts["proof.json"]);
    const loads = await (await page.request.get(network.prefix + "/load.hex")).body();
    assert.equal(hash(loads), network.job.artifacts["load.hex"]);
    const onnx = path.join(root, "evidence/k8-scenario-b-onnx-20261207T123622Z-da4c8ddb/pu3_gap/model.onnx");
    const cli = path.join(scratch, "cli-compile");
    execFileSync(compilerPython, ["-B", "fv.py", "v2", "compile", onnx, "--hop", "64", "--variant", "state",
      "--output-dir", cli, "--target", "fv2-pynq-k4_75"], { cwd: root, timeout: 300000 });
    assert.equal(hash(await fs.readFile(path.join(cli, "load.hex"))), network.job.artifacts["load.hex"]);
    const proven = JSON.parse(execFileSync(compilerPython, ["-B", "fv.py", "v2", "prove", cli, onnx, "--target", "fv2-pynq-k4_75"],
      { cwd: root, timeout: 300000, encoding: "utf8" }));
    assert.deepEqual([JSON.parse(proof), proven.result, proven.load_sha256], [proven, "PROVEN", hash(loads)]);
    receipt.verified.push("the browser job proves the compiled image for every input stream of 35 hops; its proof equals the CLI's proof of the CLI's compile");
    await fs.writeFile(path.join(output, "v2-network-job.json"), JSON.stringify(network.job, null, 2) + "\n");
    await page.locator("#build-panel").screenshot({ path: path.join(output, "v2-build.png") });
    receipt.verified.push("compiled the pu3_gap ONNX model for 2.0 from the browser; lowered model and IMEM equal the RTL-verified case and the load list equals an independent CLI compile");

    assert.equal(await page.locator("#debug-build").isHidden(), true);
    const attempts = {
      "unknown 2.0 job": (await page.request.post(service + "api/build/v2-cert", authorized)).status(),
      "missing token": (await page.request.post(service + "api/build/v2-source")).status(),
      "foreign origin": (await page.request.post(service + "api/build/v2-network",
        { headers: { ...authorized.headers, Origin: "http://evil.example" } })).status(),
      "request body": (await page.request.post(service + "api/build/v2-source",
        { ...authorized, data: "x" })).status(),
      "unlisted artifact": (await page.request.get(network.prefix + "/model.onnx")).status(),
      "post to report": (await page.request.post(service + "api/v2", authorized)).status(),
    };
    assert.deepEqual(attempts, { "unknown 2.0 job": 400, "missing token": 403, "foreign origin": 403,
      "request body": 400, "unlisted artifact": 404, "post to report": 400 });
    await fs.writeFile(path.join(output, "rejections.json"), JSON.stringify(attempts, null, 2) + "\n");
    receipt.verified.push("refused an unknown 2.0 job, missing token, foreign origin, request body, unlisted artifact and POST to the report");

    assert.deepEqual(errors, []);
    receipt.exit = 0;
  } finally {
    await browser.close();
    child.kill();
    await fs.writeFile(path.join(output, "service.log"), log);
    receipt.files_sha256 = {};
    for (const name of await fs.readdir(output)) {
      receipt.files_sha256[name] = hash(await fs.readFile(path.join(output, name)));
    }
    await fs.writeFile(path.join(output, "receipt.json"), JSON.stringify(receipt, null, 2) + "\n");
    console.log(id);
  }
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
