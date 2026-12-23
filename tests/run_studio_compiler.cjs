"use strict";

const assert = require("node:assert/strict");
const { execFileSync } = require("node:child_process");
const fs = require("node:fs/promises");
const path = require("node:path");
const { createHash, randomBytes } = require("node:crypto");
const root = path.resolve(__dirname, "..");
const { chromium } = require(path.join(root, ".tooling/studio-browser/node_modules/playwright-core"));
const [service, timeoutService, browserPath, missingToolService] = process.argv.slice(2);
const hash = (bytes) => createHash("sha256").update(bytes).digest("hex");

async function main() {
  const timestamp = new Date().toISOString().replace(/[-:]/g, "").replace(/\.\d{3}Z$/, "Z");
  const id = "k6-studio-compiler-" + timestamp + "-" + randomBytes(4).toString("hex");
  const output = path.join(root, "evidence", id);
  await fs.mkdir(output);
  const browser = await chromium.launch({ executablePath: browserPath });
  const receipt = { run_id: id, exit: 1, verified: [] };
  try {
    const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
    const errors = [];
    page.on("pageerror", (error) => errors.push(String(error)));
    await page.goto(service);
    const session = await (await page.request.get(new URL("api/health", service).href)).json();
    const authorized = { headers: { "X-FaultStudio-Session": session.session_token } };
    const diagnosed = page.waitForResponse((reply) => reply.url().endsWith("/api/doctor"));
    await page.getByRole("button", { name: "檢查本機工具" }).click();
    const doctor = await (await diagnosed).json();
    const cliDoctor = JSON.parse(execFileSync("python", ["-B", "fv.py", "doctor", "--json"],
      { cwd: root, encoding: "utf8" }));
    const toolchain = cliDoctor.tools.wsl_tools ?? cliDoctor.tools;
    assert.equal(doctor.gcc, toolchain["riscv64-unknown-elf-gcc"].exit === 0);
    assert.equal(doctor.git, cliDoctor.tools.git.exit === 0);
    assert.match(doctor.compiler_requirements.onnx, /^\d+\.\d+/);
    await page.getByText(/ONNX [0-9]+\./).waitFor();
    await fs.writeFile(path.join(output, "doctor.json"), JSON.stringify(doctor, null, 2) + "\n");
    receipt.verified.push("workbench doctor matched the CLI and imported compiler dependencies");
    const created = page.waitForResponse((reply) => reply.url().endsWith("/api/build/speech"));
    await page.getByRole("button", { name: "編譯並驗證" }).click();
    const cancelledJob = await (await created).json();
    const cancelledURL = new URL("api/builds/" + cancelledJob.id, service).href;
    const cancelledReply = page.waitForResponse((reply) => reply.url() === cancelledURL + "/cancel");
    await page.getByRole("button", { name: "取消編譯" }).click();
    assert.equal((await cancelledReply).status(), 202);
    await page.getByText("編譯已取消", { exact: true }).waitFor();
    const stopped = await (await page.request.get(cancelledURL)).json();
    assert.equal(stopped.status, "cancelled");
    assert.ok(Number.isInteger(stopped.compiler_exit) && stopped.compiler_exit !== 0);
    assert.equal((await page.request.get(cancelledURL + "/app/firmware.fvp")).status(), 409);
    assert.equal((await page.request.post(cancelledURL + "/cancel", authorized)).status(), 409);
    await fs.writeFile(path.join(output, "cancelled.json"), JSON.stringify(stopped, null, 2) + "\n");
    receipt.verified.push("cancelled actual build before allowing a fresh compile");
    for (const model of ["speech", "paderborn"]) {
      await page.goto(service);
      await page.getByLabel("建置項目", { exact: true }).selectOption(model);
      const response = page.waitForResponse((response) => response.url().endsWith("/api/build/" + model));
      await page.getByRole("button", { name: "編譯並驗證" }).click();
      const accepted = await response;
      assert.equal(accepted.status(), 202);
      const prefix = "api/builds/" + (await accepted.json()).id;
      const concurrent = await page.request.post(new URL("api/build/" + model, service).href, authorized);
      assert.equal(concurrent.status(), 409);
      await page.getByText("FaultSim 驗證通過", { exact: true }).waitFor({ timeout: 120000 });
      const job = await (await page.request.get(new URL(prefix, service).href)).json();
      assert.equal(job.verification_scope, "FaultSim");
      assert.equal(job.target, "fv1-asic-core");
      assert.deepEqual(job.operators, ["MatMulInteger", "Add", "ArgMax"]);
      assert.deepEqual(job.graph.map((node) => [node.inputs[0], node.output]),
        [["features", "products"], ["products", "logits"], ["logits", "class"]]);
      const stages = page.getByRole("list", { name: "ONNX 張量資料流" }).getByRole("listitem");
      assert.equal(await stages.count(), 3);
      assert.match(await stages.last().textContent(), /logits → class/);
      assert.equal(job.comparisons, model === "speech" ? 22 : 8);
      assert.ok(job.workspace.peak_bytes > 0);
      for (const [name, digest] of Object.entries(job.artifacts)) {
        const artifact = await page.request.get(new URL(prefix + "/" + name, service).href);
        assert.equal(artifact.status(), 200);
        assert.equal(hash(await artifact.body()), digest);
      }
      const denied = await page.request.get(new URL(prefix + "/app/initial-data.bin", service).href);
      assert.equal(denied.status(), 404);
      const debugResponse = page.waitForResponse((response) => response.url().endsWith("/" + prefix + "/debug"));
      await page.getByRole("button", { name: "在 main 設斷點" }).click();
      const debug = await (await debugResponse).json();
      await page.getByLabel("FaultDebug 結果").filter({ hasText: "單步後 PC" }).waitFor();
      assert.equal(debug.package_sha256, job.package_sha256);
      assert.equal(debug.results[1].reason, "breakpoint");
      assert.equal(debug.results[2].registers.length, 32);
      assert.equal(debug.results[4].bytes.length, 16);
      assert.equal(debug.results[5].retirements, debug.results[1].retirements + 1);
      const firmware = path.join(root, "evidence", job.receipt, "app", "firmware.fvp");
      const simulation = JSON.parse(execFileSync("python", ["-B", "fv.py", "sim", "run", firmware,
        "--target", "fv1-asic-core", "--max-steps", "100000"], { cwd: root, encoding: "utf8" }));
      assert.equal(simulation.retirements, job.retired);
      assert.equal(simulation.output.program_status, 1);
      await fs.writeFile(path.join(output, model + ".json"), JSON.stringify({ job, debug, simulation }, null, 2) + "\n");
      await page.screenshot({ path: path.join(output, model + ".png"), fullPage: true });
      if (model === "paderborn") {
        await page.setViewportSize({ width: 390, height: 844 });
        const widths = await page.evaluate(() => [document.documentElement.scrollWidth, innerWidth]);
        assert.deepEqual(widths, [390, 390]);
        await page.screenshot({ path: path.join(output, "paderborn-mobile.png"), fullPage: true });
        await page.setViewportSize({ width: 1440, height: 1000 });
      }
      receipt.verified.push(model + " build, output checks, exports, breakpoint and CLI parity");
    }
    for (const model of ["speech-network", "paderborn-network"]) {
      await page.locator("#build-model").selectOption(model);
      const created = page.waitForResponse((reply) => reply.url().endsWith("/api/build/" + model));
      await page.getByRole("button", { name: "編譯並驗證" }).click();
      const queued = await (await created).json();
      const prefix = new URL("api/builds/" + queued.id, service).href;
      await page.getByText("SDK 套件已建置並核對", { exact: true }).waitFor({ timeout: 120000 });
      const job = await (await page.request.get(prefix)).json();
      assert.equal(job.verification_scope, "SDK_BUILD");
      assert.ok(job.workspace.rings > 0);
      const afterBuild = await page.request.get(prefix + "/deployment.json");
      assert.equal(afterBuild.status(), 200);
      const manifest = await afterBuild.json();
      const download = await page.request.get(prefix + "/firmware.fvp");
      assert.equal(download.status(), 200);
      assert.equal(hash(await download.body()), manifest.files_sha256["firmware.fvp"]);
      const compilerPython = path.join(root, ".tooling/fault-cc-env/Scripts/python.exe");
      const firmware = path.join(root, ".tooling", job.receipt, "firmware.fvp");
      const explanation = JSON.parse(execFileSync(compilerPython, ["-B", "fv.py", "cc", "explain", firmware,
        "--target", "fv1-asic-core"], { cwd: root, encoding: "utf8" }));
      assert.deepEqual(manifest, explanation);
      const audited = JSON.parse(await fs.readFile(path.join(root, "evidence",
        "k8-scenario-b-audit-20261210T035958Z-8e1892f5", "receipt.json"), "utf8"));
      const network = { "speech-network": "kws10_primary_flat", "paderborn-network": "pu3_gap" }[model];
      assert.equal(job.package_sha256, audited.models[network].package_sha256);
      assert.equal((await page.request.get(prefix + "/debug")).status(), 404);
      assert.equal((await page.request.get(prefix + "/gpio-input.bin")).status(), 404);
      assert.equal(await page.getByRole("button", { name: "在 main 設斷點" }).isVisible(), false);
      await fs.writeFile(path.join(output, model + ".json"), JSON.stringify(job, null, 2) + "\n");
      await page.screenshot({ path: path.join(output, model + ".png"), fullPage: true });
      receipt.verified.push(model + " full-model SDK build, manifest, firmware download, CLI parity and rejected private endpoints");
    }
    // The timed run of the engine packages: every number on the page against the RTL receipts and a CLI run of the download.
    const evidence = async (run) => JSON.parse(await fs.readFile(path.join(root, "evidence", run, "receipt.json"), "utf8"));
    const engineRtl = (await evidence("v1-timed-rtl-20261222T222454Z-73c72555")).networks;
    const cpuAudit = (await evidence("k8-scenario-b-audit-20261210T035958Z-8e1892f5")).models;
    for (const [model, network, answer, milliseconds, faster] of [["speech-engine", "kws10_primary_flat", "yes", "324.8", "16.1"],
      ["paderborn-engine", "pu3_gap", "healthy", "44.1", "65.8"]]) {
      await page.locator("#build-model").selectOption(model);
      const created = page.waitForResponse((reply) => reply.url().endsWith("/api/build/" + model));
      await page.getByRole("button", { name: "編譯並驗證" }).click();
      const prefix = new URL("api/builds/" + (await (await created).json()).id, service).href;
      await page.getByText("完整模型已建置，FaultSim 的答案與週期數和 RTL 紀錄相同", { exact: true }).waitFor({ timeout: 120000 });
      const job = await (await page.request.get(prefix)).json();
      const rtl = engineRtl[network];
      assert.equal(job.verification_scope, "ENGINE_FAULTSIM");
      assert.deepEqual([job.package_sha256, job.logits, [job.cycles], job.rtl_boots], [rtl.package_sha256, rtl.logits, rtl.windows, 2]);
      assert.equal(job.network_cycles + job.lab_input_cycles, job.cycles);
      assert.equal(Object.values(job.functions).reduce((a, b) => a + b, 0), job.cycles);
      assert.deepEqual([job.cpu_cycles], (await evidence(cpuAudit[network].firmware_run)).kernel_cycles);
      const download = await page.request.get(prefix + "/firmware.fvp");
      assert.equal(hash(await download.body()), rtl.package_sha256);
      const cli = JSON.parse(execFileSync(path.join(root, ".tooling/fault-cc-env/Scripts/python.exe"), ["-B", "fv.py", "cc", "run",
        path.join(root, ".tooling", job.receipt, "firmware.fvp"), "--target", "fv1-asic-core"], { cwd: root, encoding: "utf8" }));
      assert.deepEqual(await (await page.request.get(prefix + "/faultsim.json")).json(), cli);
      const shown = await page.locator("#build-result").textContent();
      for (const part of ["答案  " + answer + "  ·  logits " + rtl.logits.join(" / "), "週期  " + rtl.windows[0].toLocaleString("en-US"),
        "25 MHz 下 " + milliseconds + " ms", "現在快 " + faster + " 倍", "fv_nn_v1_run", rtl.package_sha256]) {
        assert.ok(shown.includes(part), part);
      }
      await fs.writeFile(path.join(output, model + ".json"), JSON.stringify(job, null, 2) + "\n");
      await page.screenshot({ path: path.join(output, model + ".png"), fullPage: true });
      receipt.verified.push(model + " build, timed FaultSim run, RTL answer and cycles, CLI parity");
    }
    await page.locator("#build-model").selectOption("scenario-a");
    const sourceCreated = page.waitForResponse((reply) => reply.url().endsWith("/api/build/scenario-a"));
    await page.getByRole("button", { name: "編譯並驗證" }).click();
    const sourceQueue = await (await sourceCreated).json();
    const sourcePrefix = new URL("api/builds/" + sourceQueue.id, service).href;
    await page.getByText("SDK 套件已建置並核對", { exact: true }).waitFor({ timeout: 120000 });
    const sourceJob = await (await page.request.get(sourcePrefix)).json();
    assert.equal(sourceJob.verification_scope, "SDK_SOURCE");
    const fixture = JSON.parse(await fs.readFile(path.join(root, "evidence",
      "k9-scenario-a-repro-20261207T125818Z-201008fc", "receipt.json")));
    assert.equal(sourceJob.source_sha256, fixture.matching.source_sha256);
    assert.equal(sourceJob.package_sha256, fixture.matching.package_sha256);
    for (const [name, digest] of Object.entries(sourceJob.artifacts)) {
      const downloaded = await page.request.get(sourcePrefix + "/" + name);
      assert.equal(downloaded.status(), 200);
      assert.equal(hash(await downloaded.body()), digest);
    }
    assert.equal((await page.request.get(sourcePrefix + "/debug")).status(), 404);
    const executed = page.waitForResponse((reply) => reply.url() === sourcePrefix + "/simulate");
    await page.getByRole("button", { name: "執行這份韌體" }).click();
    const execution = await (await executed).json();
    const firmware = path.join(root, "evidence", sourceJob.receipt, "firmware.fvp");
    const cliExecution = JSON.parse(execFileSync("python", ["-B", "fv.py", "sim", "run", firmware,
      "--target", "fv1-asic-core", "--max-steps", "1024"], { cwd: root, encoding: "utf8" }));
    assert.deepEqual(execution.result, cliExecution);
    assert.equal(execution.package_sha256, sourceJob.package_sha256);
    await page.getByText(/程式狀態 1 · GPIO 14 · UART A/).waitFor();
    await fs.writeFile(path.join(output, "c-source.json"), JSON.stringify({ sourceJob, execution }, null, 2) + "\n");
    await page.screenshot({ path: path.join(output, "c-source.png"), fullPage: true });
    receipt.verified.push("Scenario A C build matches the clean-checkout package and the same downloaded package runs in FaultSim");
    await page.locator("#build-model").selectOption("scenario-c");
    const runtimeCreated = page.waitForResponse((reply) => reply.url().endsWith("/api/build/scenario-c"));
    await page.getByRole("button", { name: "編譯並驗證" }).click();
    const runtimeQueue = await (await runtimeCreated).json();
    const runtimePrefix = new URL("api/builds/" + runtimeQueue.id, service).href;
    await page.getByText("FaultOS 韌體已建置並通過 FaultSim", { exact: true }).waitFor({ timeout: 120000 });
    const runtimeJob = await (await page.request.get(runtimePrefix)).json();
    assert.equal(runtimeJob.verification_scope, "FAULTOS_SIM");
    assert.equal(runtimeJob.uart, "I");
    assert.deepEqual(runtimeJob.inputs_per_model, { speech: 128, bearing: 128 });
    for (const [name, digest] of Object.entries(runtimeJob.artifacts)) {
      const downloaded = await page.request.get(runtimePrefix + "/" + name);
      assert.equal(downloaded.status(), 200);
      assert.equal(hash(await downloaded.body()), digest);
    }
    assert.equal((await page.request.get(runtimePrefix + "/debug")).status(), 404);
    await page.locator("#build-result").filter({ hasText: "UART 完成標記  I" }).waitFor();
    const cliDir = path.join(root, ".tooling", "studio-os-cli-" + randomBytes(4).toString("hex"));
    const modelFit = path.join(root, "evidence", "k4-os-model-fit-20261204T100125Z-30784f6b", "receipt.json");
    const cliBuild = JSON.parse(execFileSync("python", ["-B", "fv.py", "os", "build", "--target", "fv1-asic-core",
      "--models", modelFit, "--output-dir", cliDir], { cwd: root, encoding: "utf8" }));
    assert.equal(cliBuild.package_sha256, runtimeJob.package_sha256);
    assert.equal(cliBuild.models_sha256, runtimeJob.models_sha256);
    const cliRuntime = JSON.parse(execFileSync("python", ["-B", "fv.py", "sim", "run", path.join(cliDir, "firmware.fvp"),
      "--target", "fv1-asic-core", "--max-steps", "2000000"], { cwd: root, encoding: "utf8", maxBuffer: 64 << 20 }));
    const studioRuntime = JSON.parse(await fs.readFile(path.join(root, "evidence", runtimeJob.receipt, "faultsim.json"), "utf8"));
    assert.deepEqual(cliRuntime, studioRuntime);
    assert.equal(cliRuntime.retirements, runtimeJob.retired);
    await fs.writeFile(path.join(output, "scenario-c.json"), JSON.stringify({ runtimeJob, cliBuild: { package_sha256: cliBuild.package_sha256,
      models_sha256: cliBuild.models_sha256 }, cli_faultsim_halt: cliRuntime.halt, cli_faultsim_output: cliRuntime.output }, null, 2) + "\n");
    await page.screenshot({ path: path.join(output, "scenario-c.png"), fullPage: true });
    receipt.verified.push("Scenario C FaultOS two-model and non-AI build runs in FaultSim; a separate CLI build gives the same package and execution");
    const unsupported = await page.request.post(new URL("api/build/unknown", service).href);
    assert.equal(unsupported.status(), 400);
    assert.match(await page.locator("#report-target").textContent(), /此目標不支援任意韌體上板/);
    const reportResponse = page.waitForResponse((response) => response.url().endsWith("/api/rtl-report"));
    await page.getByRole("button", { name: "重算 RTL 報表" }).click();
    const report = await (await reportResponse).json();
    await page.getByText("RTL 報表核對通過", { exact: true }).waitFor();
    assert.equal(report.evidence, "recorded_rtl");
    assert.equal(report.tasks.non_ai_dispatches_per_boot, 1024);
    assert.deepEqual(report.profile.boots.map((boot) => boot.marker_interval_cycles), [8297196, 8297196]);
    assert.ok(report.profile.boots.every((boot) => boot.cpi === null));
    const recorded = path.join(root, "evidence", report.profile.run_id, "receipt.json");
    const rawProfile = JSON.parse(execFileSync("python", ["-B", "fv.py", "debug", "profile", recorded],
      { cwd: root, encoding: "utf8" }));
    assert.deepEqual(report.profile, rawProfile);
    await fs.writeFile(path.join(output, "rtl-report.json"), JSON.stringify(report, null, 2) + "\n");
    await page.screenshot({ path: path.join(output, "rtl-report.png"), fullPage: true });
    receipt.verified.push("recorded RTL task and profile report, CLI parity, board capability");
    const ppaResponse = page.waitForResponse((response) => response.url().endsWith("/api/ppa"));
    await page.getByRole("button", { name: "核對歷史 PPA" }).click();
    const ppa = await (await ppaResponse).json();
    await page.getByText("歷史 PPA 核對通過", { exact: true }).waitFor();
    assert.equal(ppa.evidence, "HISTORICAL_REPORT");
    assert.equal(ppa.rows, 180);
    assert.equal(ppa.die_area_um2.H0, 8250000);
    assert.equal(ppa.die_area_um2.H1, 7945990);
    await fs.writeFile(path.join(output, "ppa-report.json"), JSON.stringify(ppa, null, 2) + "\n");
    receipt.verified.push("archived H0/H1 PPA via pinned hardware checkout");
    const sweepResponse = page.waitForResponse((response) => response.url().endsWith("/api/sweep"));
    await page.getByRole("button", { name: "核對 FPGA 設計探索" }).click();
    const sweep = await (await sweepResponse).json();
    await page.getByText("FPGA 合成紀錄核對通過", { exact: true }).waitFor();
    assert.equal(sweep.evidence, "SYNTH");
    assert.deepEqual(sweep.rows.filter((row) => row.pareto).map((row) => row.id), ["balanced", "barrel"]);
    assert.deepEqual(sweep.rows.map((row) => row.lut_count), [1546, 1628, 1553]);
    await fs.writeFile(path.join(output, "sweep-report.json"), JSON.stringify(sweep, null, 2) + "\n");
    await page.screenshot({ path: path.join(output, "sweep-report.png"), fullPage: true });
    receipt.verified.push("three real synthesis candidates and recomputed FPGA Pareto frontier");
    await page.goto(timeoutService);
    await page.getByRole("button", { name: "核對歷史 PPA" }).click();
    await page.getByText("本機服務未指定硬體儲存庫", { exact: true }).waitFor();
    await page.getByRole("button", { name: "編譯並驗證" }).click();
    await page.getByText("編譯逾時", { exact: true }).waitFor();
    assert.equal(await page.getByRole("button", { name: "在 main 設斷點" }).isVisible(), false);
    if (missingToolService) {
      await page.goto(missingToolService);
      await page.getByRole("button", { name: "檢查本機工具" }).click();
      await page.getByText(/無法載入 ONNX 與 NumPy/).waitFor();
      await page.getByRole("button", { name: "編譯並驗證" }).click();
      await page.getByText("編譯或驗證失敗", { exact: true }).waitFor();
      receipt.verified.push("actual missing compiler interpreter reported by doctor and build");
    }
    assert.deepEqual(errors, []);
    receipt.verified.push("busy guard, unlisted model and artifact rejection, actual process timeout");
    receipt.exit = 0;
  } finally {
    await browser.close();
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
