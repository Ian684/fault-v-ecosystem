"use strict";
// Chromium check of FaultStudio workspace selection: allowlisted folders, listed C sources,
// a real SDK build and FaultSim run with CLI parity, and rejection of unsafe or unlisted paths.
// Usage: node tests/run_studio_workspace.cjs SERVICE_PYTHON COMPILER_PYTHON BROWSER [PORT]

const assert = require("node:assert/strict");
const { execFileSync, spawn } = require("node:child_process");
const fs = require("node:fs/promises");
const path = require("node:path");
const { createHash, randomBytes } = require("node:crypto");
const root = path.resolve(__dirname, "..");
const { chromium } = require(path.join(root, ".tooling/studio-browser/node_modules/playwright-core"));
const [servicePython, compilerPython, browserPath, port = "8771"] = process.argv.slice(2);
const hash = (bytes) => createHash("sha256").update(bytes).digest("hex");
const service = "http://127.0.0.1:" + port + "/";

// dot4 of signed bytes (1, 2, -3, 4) with (2, 2, 2, 2) is 2 * 4 = 8.
const BLINK = `#include "fault_v_isa.h"
#include "mmio.h"

int main(void)
{
    int32_t score = fv_isa_dot4(0x04fd0201u, 0x02020202u);
    if (score != 8)
        return 2;
    REG32(GPIO_OUT) = (uint32_t)score;
    REG32(UART_DATA) = 'W';
    return 1;
}
`;
const BETA = `#include "fault_v_isa.h"
#include "mmio.h"

int main(void)
{
    REG32(UART_DATA) = 'B';
    return 1;
}
`;

const FAULT = `int main(void)
{
    *(volatile unsigned *)0x30000000u = 1u;
    return 1;
}
`;
const FOREVER = `int main(void)
{
    for (;;)
        ;
}
`;

async function fixtures(folder) {
  const alpha = path.join(folder, "alpha");
  const beta = path.join(folder, "beta");
  await fs.mkdir(alpha, { recursive: true });
  await fs.mkdir(beta);
  await fs.writeFile(path.join(alpha, "blink.c"), BLINK);
  await fs.writeFile(path.join(alpha, "broken.c"), "int main(void) { return missing_symbol; }\n");
  await fs.writeFile(path.join(alpha, "notes.txt"), "not a source\n");
  await fs.writeFile(path.join(alpha, "huge.c"), "/*" + "x".repeat(70 * 1024) + "*/\nint main(void) { return 1; }\n");
  await fs.mkdir(path.join(alpha, "folder.c"));
  await fs.writeFile(path.join(folder, "outside.c"), BLINK);
  await fs.writeFile(path.join(beta, "uart.c"), BETA);
  await fs.writeFile(path.join(beta, "fault.c"), FAULT);
  await fs.writeFile(path.join(beta, "forever.c"), FOREVER);
  let link = "created";
  try {
    await fs.symlink(path.join(folder, "outside.c"), path.join(alpha, "link.c"), "file");
  } catch (error) {
    link = "not created: " + error.code;
  }
  return { alpha, beta, link };
}

async function waitForService(child) {
  for (let attempt = 0; attempt < 80; attempt += 1) {
    if (child.exitCode !== null) throw new Error("service exited " + child.exitCode);
    try {
      const reply = await fetch(service + "api/health");
      if (reply.ok) return;
    } catch {}
    await new Promise((resolve) => setTimeout(resolve, 250));
  }
  throw new Error("service did not start");
}

async function main() {
  const timestamp = new Date().toISOString().replace(/[-:]/g, "").replace(/\.\d{3}Z$/, "Z");
  const id = "k6-studio-workspace-" + timestamp + "-" + randomBytes(4).toString("hex");
  const output = path.join(root, "evidence", id);
  const scratch = path.join(root, ".tooling", id);
  await fs.mkdir(output);
  const made = await fixtures(scratch);
  const receipt = { run_id: id, exit: 1, symlink_fixture: made.link, verified: [] };
  const child = spawn(servicePython, ["-B", "packages/fault-studio/serve.py", "--port", port,
    "--compiler-python", compilerPython, "--compile-timeout", "300",
    "--workspace", made.alpha, "--workspace", made.beta], { cwd: root, stdio: ["ignore", "pipe", "pipe"] });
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

    const listing = await (await page.request.get(service + "api/workspace")).json();
    assert.deepEqual(listing.workspaces.map((item) => [item.id, item.name, item.sources.map((source) => source.name)]),
      [["w0", "alpha", ["blink.c", "broken.c"]], ["w1", "beta", ["fault.c", "forever.c", "uart.c"]]]);
    await fs.writeFile(path.join(output, "workspace.json"), JSON.stringify(listing.workspaces, null, 2) + "\n");
    receipt.verified.push("listing shows only regular top-level C files within the size limit; text, oversize, folder and link entries are hidden");

    await page.getByLabel("原始碼資料夾").waitFor();
    await page.getByText("2 個 C 原始檔可建置", { exact: false }).waitFor();
    await page.getByLabel("原始碼資料夾").selectOption("w1");
    await page.getByText("3 個 C 原始檔可建置：fault.c", { exact: false }).waitFor();
    const betaOptions = await page.locator("#build-model optgroup option").evaluateAll((items) => items.map((item) => item.value));
    assert.deepEqual(betaOptions, ["workspace/w1/fault.c", "workspace/w1/forever.c", "workspace/w1/uart.c"]);
    await page.getByLabel("原始碼資料夾").selectOption("w0");
    const alphaOptions = await page.locator("#build-model optgroup option").evaluateAll((items) => items.map((item) => item.value));
    assert.deepEqual(alphaOptions, ["workspace/w0/blink.c", "workspace/w0/broken.c"]);
    receipt.verified.push("switching folders replaces the selectable sources");

    await page.getByLabel("建置項目", { exact: true }).selectOption("workspace/w0/blink.c");
    const created = page.waitForResponse((reply) => reply.url().endsWith("/api/build/workspace/w0/blink.c"));
    await page.getByRole("button", { name: "編譯並驗證" }).click();
    assert.equal((await created).status(), 202);
    await page.getByText("SDK 套件已建置並核對", { exact: true }).waitFor({ timeout: 300000 });
    const jobs = await page.locator("#build-links a").first().getAttribute("href");
    const jobURL = new URL(jobs.split("/").slice(0, 4).join("/"), service).href;
    const job = await (await page.request.get(jobURL)).json();
    const sourceBytes = await fs.readFile(path.join(made.alpha, "blink.c"));
    assert.equal(job.verification_scope, "SDK_WORKSPACE_SOURCE");
    assert.equal(job.workspace, "w0");
    assert.equal(job.source, "blink.c");
    assert.equal(job.source_sha256, hash(sourceBytes));
    assert.match(await page.locator("#build-result").innerText(), /工作區原始檔 {2}blink\.c/);
    const downloaded = await page.request.get(jobURL + "/firmware.fvp");
    assert.equal(hash(await downloaded.body()), job.package_sha256);
    const simulated = page.waitForResponse((reply) => reply.url() === jobURL + "/simulate");
    await page.getByRole("button", { name: "執行這份韌體" }).click();
    const execution = await (await simulated).json();
    await page.getByText(/GPIO 8 · UART W/).waitFor();
    assert.deepEqual(execution.result.output, { gpio_out: 8, uart_data: 87, program_status: 1 });

    const cliOut = path.join(scratch, "cli");
    const cliBuild = JSON.parse(execFileSync(compilerPython, ["-B", "fv.py", "firmware", "build", "--source",
      path.join(made.alpha, "blink.c"), "--target", "fv1-asic-core", "--output-dir", cliOut], { cwd: root, encoding: "utf8" }));
    assert.equal(cliBuild.package_sha256, job.package_sha256);
    const cliSim = JSON.parse(execFileSync(compilerPython, ["-B", "fv.py", "sim", "run", path.join(cliOut, "firmware.fvp"),
      "--target", "fv1-asic-core", "--max-steps", "100000"], { cwd: root, encoding: "utf8" }));
    assert.deepEqual(cliSim, execution.result);
    await fs.writeFile(path.join(output, "workspace-build.json"), JSON.stringify({ job, execution,
      cli: { package_sha256: cliBuild.package_sha256, simulation: cliSim } }, null, 2) + "\n");
    await page.screenshot({ path: path.join(output, "workspace-build.png"), fullPage: true });
    receipt.verified.push("built a user C file from the selected workspace, ran it in FaultSim and matched an independent CLI build and run");

    await page.getByLabel("建置項目", { exact: true }).selectOption("workspace/w0/broken.c");
    await page.getByRole("button", { name: "編譯並驗證" }).click();
    await page.getByText("SDK 拒絕這份 C 原始檔", { exact: true }).waitFor({ timeout: 300000 });
    assert.equal(await page.getByRole("button", { name: "執行這份韌體" }).isVisible(), false);
    assert.match(await page.locator("#build-result").innerText(), /error: .*missing_symbol/);
    receipt.verified.push("a C source that does not compile is reported as rejected without artifacts, with the compiler's own message");

    await page.getByLabel("原始碼資料夾").selectOption("w1");
    const shown = {};
    for (const name of ["uart.c", "fault.c", "forever.c"]) {
      await page.getByLabel("建置項目", { exact: true }).selectOption("workspace/w1/" + name);
      await page.getByRole("button", { name: "編譯並驗證" }).click();
      const run = page.getByRole("button", { name: "執行這份韌體" });
      await run.waitFor({ timeout: 300000 });
      const reply = page.waitForResponse((response) => response.url().endsWith("/simulate"));
      await run.click();
      assert.equal((await reply).status(), 200);
      await page.locator("#debug-result").filter({ hasNotText: "FaultSim 執行中" }).waitFor();
      shown[name] = await page.locator("#debug-result").innerText();
    }
    assert.match(shown["uart.c"], /程式狀態 1 · GPIO 未寫入 · UART B/);
    assert.match(shown["fault.c"], /停在 PC 0x[0-9A-F]{8}：不能寫入的位址 0x30000000/);
    assert.equal(shown["forever.c"], "執行 100000 條指令後程式還沒有結束");
    await fs.writeFile(path.join(output, "program-ends.json"), JSON.stringify(shown, null, 2) + "\n");
    await page.screenshot({ path: path.join(output, "program-ends.png"), fullPage: true });
    receipt.verified.push("a program that writes no GPIO, one that faults and one that never ends are each reported as what they did");

    const attempts = {};
    const post = async (route, options = authorized) =>
      (attempts[route + (options === authorized ? "" : " (" + Object.keys(options.headers ?? {}).join(",") + ")")] =
        (await page.request.post(service + route, options)).status());
    assert.equal(await post("api/build/workspace/w0/huge.c"), 404);
    assert.equal(await post("api/build/workspace/w0/link.c"), 404);
    assert.equal(await post("api/build/workspace/w0/folder.c"), 404);
    assert.equal(await post("api/build/workspace/w0/outside.c"), 404);
    assert.equal(await post("api/build/workspace/w9/blink.c"), 404);
    assert.equal(await post("api/build/workspace/w0/notes.txt"), 400);
    assert.equal(await post("api/build/workspace/w0/..%2Foutside.c"), 400);
    assert.equal(await post("api/build/workspace/w0/%2E%2E%5Coutside.c"), 400);
    assert.equal(await post("api/build/workspace/w0/blink.c?x=1"), 400);
    assert.equal(await post("api/build/workspace/w0/blink.c", {}), 403);
    assert.equal(await post("api/build/workspace/w0/blink.c",
      { headers: { ...authorized.headers, Origin: "http://evil.example" } }), 403);
    await fs.writeFile(path.join(output, "rejections.json"), JSON.stringify(attempts, null, 2) + "\n");
    receipt.verified.push("rejected oversize, link, folder, outside, unknown-workspace, non-C, encoded traversal, query, missing-token and foreign-origin requests");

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
