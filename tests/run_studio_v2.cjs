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
    assert.deepEqual([report.board.passed, report.board.total], [16, 16]);
    receipt.lock_status = report.status;
    const profile = await (await page.request.get(service + "api/v2-profile")).json();
    assert.equal(profile.target, "fv2-pynq-k4_75");
    assert.equal(profile.physical_single_step, false);
    assert.equal(profile.cpi, null);
    assert.equal(profile.mac_active_utilization, null);
    {
      // Recompute pu3_gap's per-hop cycle intervals from the raw board JSONL, independently of the profiler.
      const raw = await fs.readFile(path.join(root, "evidence", report.board.run, "pu3_gap.jsonl"), "utf8");
      const boots = raw.split("\n").filter(Boolean).map(JSON.parse).filter((e) => e.event === "boot");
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
    await page.getByText("實板 16/16 通過", { exact: false }).waitFor();
    const rows = await page.locator("#v2-cases tr").count();
    assert.equal(rows, 1 + report.nn.cases.length + Object.keys(report.os.cases).length);
    for (const item of report.nn.cases) {
      assert.deepEqual(item.matching, [item.hops, item.hops]);
      assert.deepEqual(report.board.cases[item.case], { boots: [item.hops, item.hops], verdict: "PASS" });
    }
    const pu3 = page.locator("#v2-cases tr").filter({ has: page.locator("td:first-child", { hasText: /^pu3_gap$/ }) });
    assert.match(await pu3.innerText(), /40 \/ 40（PASS）/);
    await page.getByText("RTL 突變 9/9 被抓到", { exact: false }).waitFor();
    await fs.writeFile(path.join(output, "v2-report.json"), JSON.stringify(report, null, 2) + "\n");
    await page.locator("#v2-panel").screenshot({ path: path.join(output, "v2-panel.png") });
    receipt.verified.push("2.0 panel shows the locked target as ACTIVE and, from hash-checked receipts, every RTL case and all 16 board cases at full agreement on both boots");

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
    const loads = await (await page.request.get(network.prefix + "/load.hex")).body();
    assert.equal(hash(loads), network.job.artifacts["load.hex"]);
    const onnx = path.join(root, "evidence/k8-scenario-b-onnx-20261207T123622Z-da4c8ddb/pu3_gap/model.onnx");
    const cli = path.join(scratch, "cli-compile");
    execFileSync(compilerPython, ["-B", "fv.py", "v2", "compile", onnx, "--hop", "64", "--variant", "state",
      "--output-dir", cli, "--target", "fv2-pynq-k4_75"], { cwd: root, timeout: 300000 });
    assert.equal(hash(await fs.readFile(path.join(cli, "load.hex"))), network.job.artifacts["load.hex"]);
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
