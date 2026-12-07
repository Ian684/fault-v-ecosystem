"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const path = require("node:path");
const { createHash, randomBytes } = require("node:crypto");
const { pathToFileURL } = require("node:url");

const root = path.resolve(__dirname, "..");
const tools = path.join(root, ".tooling", "studio-browser", "node_modules", "playwright-core");
const { chromium } = require(tools);
const base = process.argv[2];
const browserPath = process.argv[3];
const service = process.argv[4];

async function main() {
  const timestamp = new Date().toISOString().replace(/[-:]/g, "").replace(/\.\d{3}Z$/, "Z");
  const run = "k6-studio-demo-" + timestamp + "-" + randomBytes(4).toString("hex");
  const folder = path.join(root, "evidence", run);
  await fs.mkdir(folder);
  const browser = await chromium.launch({ executablePath: browserPath });
  const errors = [];
  try {
    const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
    page.on("pageerror", (error) => errors.push(String(error)));
    const response = await page.goto(new URL("index.html", base).href);
    assert.equal(response.status(), 200);
    await page.getByRole("heading", { name: "韌體啟動回放" }).waitFor();
    const events = page.locator("#milestones .event");
    assert.equal(await events.count(), 5);
    await events.first().click();
    assert.equal(await page.locator("#clock").textContent(), "49.820 ms");
    assert.equal(await page.locator("#debug").textContent(), "0x0");
    await events.last().click();
    assert.equal(await page.locator("#debug").textContent(), "0x1205");
    await page.screenshot({ path: path.join(folder, "studio.png"), fullPage: true });
    const zoom = page.getByRole("button", { name: "事件放大" });
    await zoom.click();
    assert.equal(await zoom.getAttribute("aria-pressed"), "true");
    await page.screenshot({ path: path.join(folder, "event-detail.png"), fullPage: true });
    await zoom.click();
    await page.getByRole("button", { name: "回到起點" }).click();
    await page.getByRole("button", { name: "播放" }).click();
    await page.waitForFunction(() => Number(document.getElementById("position").value) > 12);
    await page.getByRole("button", { name: "暫停" }).click();
    const slider = page.getByRole("slider");
    await slider.focus();
    await slider.press("End");
    assert.equal(await page.locator("#debug").textContent(), "0x1205");
    await page.getByRole("link", { name: "專案展示" }).click();
    await page.getByRole("heading", { name: "面向邊緣 AI 推論的 RISC‑V 自訂指令 SoC" }).waitFor();
    const modelLedger = await page.request.get(await page.getByRole("link", { name: "查看完整模型收據" }).evaluate((link) => link.href));
    assert.equal(modelLedger.status(), 200);
    const models = Object.values((await modelLedger.json()).models);
    assert.equal(models.length, 2);
    assert.equal(await page.locator('[data-value="model_boots"]').textContent(), String(models.reduce((a, m) => a + m.rtl_boots.length, 0)));
    const workloadLedger = await page.request.get(await page.getByRole("link", { name: "查看排程與復原收據" }).evaluate((link) => link.href));
    assert.equal(workloadLedger.status(), 200);
    const { tasks } = await workloadLedger.json();
    assert.equal(await page.locator('[data-value="joint_inputs"]').textContent(), String(tasks.classifier_tasks.reduce((a, t) => a + t.joint_inputs, 0)));
    await page.screenshot({ path: path.join(folder, "showcase.png"), fullPage: true });
    await page.getByRole("link", { name: "開啟操作展示" }).click();
    await page.getByRole("heading", { name: "韌體啟動回放" }).waitFor();
    await page.setViewportSize({ width: 390, height: 844 });
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), true);
    assert.equal(await events.count(), 5);
    await page.screenshot({ path: path.join(folder, "mobile.png"), fullPage: true });

    const offline = await browser.newPage();
    offline.on("pageerror", (error) => errors.push(String(error)));
    const index = path.join(root, "packages", "fault-studio", "dist", "index.html");
    await offline.goto(pathToFileURL(index).href);
    await offline.locator("#milestones .event").last().click();
    assert.equal(await offline.locator("#debug").textContent(), "0x1205");
    const negativeResults = [];
    if (service) {
      const live = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
      live.on("pageerror", (error) => errors.push(String(error)));
      await live.goto(service);
      await live.getByRole("button", { name: "重新驗證波形" }).click();
      await live.getByRole("status").filter({ hasText: "FaultDebug 驗證通過" }).waitFor();
      const link = await live.getByRole("link", { name: "查看原始收據" }).getAttribute("href");
      const evidence = await live.request.get(new URL(link, service).href);
      assert.equal((await evidence.json()).exit, 0);
      await live.getByRole("button", { name: "執行 FaultSim" }).click();
      await live.getByRole("status").filter({ hasText: "133 條退休指令 · 8 筆 DMA 交易" }).waitFor();
      await live.getByLabel("目標契約").selectOption("fv1-fpga-demo");
      await live.getByRole("status").filter({ hasText: "固定 ROM，停用韌體建置" }).waitFor();
      assert.equal(await live.getByRole("button", { name: "編譯並驗證" }).isDisabled(), true);
      const fpga = await (await live.request.get(new URL("api/targets/fv1-fpga-demo", service).href)).json();
      assert.equal(fpga.boot_protocol.kind, "fixed_rom");
      await live.getByLabel("目標契約").selectOption("fv1-asic-core");
      await live.getByRole("status").filter({ hasText: "支援 v1 UART 韌體建置" }).waitFor();
      assert.equal(await live.getByRole("button", { name: "編譯並驗證" }).isEnabled(), true);
      await live.getByRole("button", { name: "核對 PYNQ-Z2 實板紀錄" }).click();
      await live.getByRole("status").filter({ hasText: "封存實板收據核對通過" }).waitFor();
      const board = await live.request.get(new URL("api/archived-board-report", service).href);
      assert.equal(board.status(), 200);
      const archived = await board.json();
      assert.equal(archived.evidence_level, "BOARD_RECORD_REVIEW");
      assert.equal(archived.normal.distinct_windows, 12000);
      assert.equal(archived.sustained.windows, 1420000);
      assert.equal(archived.replays, 1408000);
      assert.equal(archived.logit_mismatches + archived.class_mismatches, 0);
      assert.match(await live.locator("#board-archive-result").textContent(), /1,420,000/);
      await live.getByRole("button", { name: "封裝並核對 RTL UART 紀錄" }).click();
      await live.getByRole("status").filter({ hasText: "RTL UART 封包與收據核對通過" }).waitFor();
      const transport = await live.locator("#transport-result").textContent();
      assert.match(transport, /2 次 RTL 開機/);
      assert.match(transport, /afd964749ff740179874be8d0aad14f28d1b3db15be6de844a5229af92f5cba9/);
      assert.match(transport, /BLOCKED_BOARD/);
      await live.getByRole("button", { name: "重算排程比較" }).click();
      await live.getByRole("status").filter({ hasText: "排程比較重算完成" }).waitFor();
      const benchmark = await live.locator("#benchmark-result").textContent();
      assert.match(benchmark, /SIM · L2 · cycles · LIMITED/);
      assert.match(benchmark, /8,297,196/);
      assert.match(benchmark, /8,331,417/);
      assert.match(benchmark, /有效配對 2 \/ 2/);
      await live.getByRole("button", { name: "核對任務等候紀錄" }).click();
      await live.getByRole("status").filter({ hasText: "任務等候紀錄核對通過" }).waitFor();
      const waits = await (await live.request.get(new URL("api/scheduler", service).href)).json();
      assert.equal(waits.evidence_level, "SIM");
      assert.equal(waits.rows.length, 18);
      assert.ok(waits.rows.every((row) => row.p95 === 2 && row.max === 2));
      assert.equal(waits.rows.filter((row) => row.task === "monitor" && row.dispatches === 1024).length, 6);
      assert.match(await live.locator("#scheduler-result").textContent(), /就緒期間其他任務的派發次數/);
      await live.getByRole("button", { name: "核對情境 A 實板輸出" }).click();
      await live.getByRole("status").filter({ hasText: "情境 A 實板輸出核對通過" }).waitFor();
      const physical = await live.locator("#physical-a-result").textContent();
      assert.match(physical, /BOARD_MEASURED/);
      assert.equal((physical.match(/b27929a1/g) || []).length, 2);
      assert.match(physical, /04030201@688.*0403feff@708.*0000000e@717.*00000002@726/);
      assert.match(physical, /38 \/ 38 ticks/);
      assert.match(physical, /實板單步停用/);
      await live.getByRole("button", { name: "核對情境 B 實板模型" }).click();
      await live.getByRole("status").filter({ hasText: "情境 B 實板模型核對通過" }).waitFor();
      const physicalModels = await live.locator("#physical-b-result").textContent();
      assert.match(physicalModels, /kws10_primary_flat/);
      assert.match(physicalModels, /pu3_gap/);
      assert.match(physicalModels, /789, -3094, 291/);
      assert.equal((physicalModels.match(/78ea611e/g) || []).length, 2);
      await live.getByRole("button", { name: "核對情境 C 排程與復原" }).click();
      await live.getByRole("status").filter({ hasText: "情境 C 實板排程與復原核對通過" }).waitFor();
      const runtime = await live.locator("#physical-c-result").textContent();
      assert.equal((runtime.match(/單獨 8\/12 · 交錯 128\/128 · 非 AI 1,024/g) || []).length, 2);
      assert.equal((runtime.match(/DMA 256 字 · DOT4 重送 10/g) || []).length, 2);
      assert.equal((runtime.match(/01d9dc11/g) || []).length, 2);
      await live.getByRole("button", { name: "核對情境 D 推論策略與 FPGA 設計" }).click();
      await live.getByRole("status").filter({ hasText: "情境 D 收據核對通過" }).waitFor();
      const policy = live.locator("#scenario-d-policy tr");
      const front = live.locator("#scenario-d-frontier tr");
      assert.deepEqual(await policy.locator("th, td").allTextContents(),
        ["pair", "2147", "5601", "5539", "0", "class", "2147", "3010", "2948", "0"]);
      assert.deepEqual(await front.locator("th, td").allTextContents(),
        ["C01", "9745", "322.4", "C02", "9745", "322.4", "C06", "9456", "332.0"]);
      assert.match(await live.locator("#scenario-d-result").textContent(), /正式配對消融待完成/);
      await live.locator("#scenario-d-result").screenshot({ path: path.join(folder, "scenario-d.png") });
      const health = await (await live.request.get(new URL("api/health", service).href)).json();
      const negatives = [
        ["POST", "api/unknown", {}, 400],
        ["POST", "api/verify-waveform?preview=1", {}, 400],
        ["POST", "api/verify-waveform", { data: "unexpected" }, 400],
        ["POST", "api/verify-waveform", { headers: { "Sec-Fetch-Site": "cross-site" } }, 400],
        ["POST", "api/verify-waveform", {}, 403],
        ["POST", "api/verify-waveform", { headers: { "X-FaultStudio-Session": "incorrect" } }, 403],
        ["POST", "api/verify-waveform",
          { headers: { Origin: "http://example.invalid", "X-FaultStudio-Session": health.session_token } }, 403],
        ["GET", "api/verify-waveform", {}, 404],
        ["GET", "api/targets/unregistered", {}, 404],
        ["GET", "evidence/unknown/receipt.json", {}, 404],
        ["GET", "serve.py", {}, 404],
        ["GET", ".git/config", {}, 404],
        ["GET", "evidence/", {}, 404],
        ["GET", "api/health", { headers: { Host: "example.invalid" } }, 403],
        ["HEAD", "serve.py", {}, 404],
        ["POST", "api/archived-board-report", {}, 400],
        ["POST", "api/benchmark", {}, 400],
        ["POST", "api/scheduler", {}, 400],
        ["POST", "api/physical-scenario-a", {}, 400],
        ["POST", "api/physical-scenario-b", {}, 400],
        ["POST", "api/physical-scenario-c", {}, 400],
        ["POST", "api/scenario-d", {}, 400],
        ["POST", "api/rtl-transport", { data: "unexpected" }, 400],
        ["POST", "api/rtl-transport", { headers: { "Sec-Fetch-Site": "cross-site" } }, 400],
      ];
      for (const [method, route, options, status] of negatives) {
        const rejected = await live.request.fetch(new URL(route, service).href, { ...options, method });
        assert.equal(rejected.status(), status);
        negativeResults.push({ method, route, status });
      }
      await live.screenshot({ path: path.join(folder, "live-verified.png"), fullPage: true });
    }
    assert.deepEqual(errors, []);
    const files = {};
    const screenshots = ["studio.png", "event-detail.png", "showcase.png", "mobile.png"];
    if (service) screenshots.push("live-verified.png", "scenario-d.png");
    for (const name of screenshots) {
      files[name] = createHash("sha256").update(await fs.readFile(path.join(folder, name))).digest("hex");
    }
    const sources = {};
    for (const item of ["dist/index.html", "dist/showcase.html", "dist/studio.js", "dist/style.css",
      "dist/evidence.js", "dist/report.js", "serve.py"]) {
      const file = "packages/fault-studio/" + item;
      sources[file] = createHash("sha256").update(await fs.readFile(path.join(root, file))).digest("hex");
    }
    const receipt = { run_id: run, exit: 0, browser: `Playwright Chromium ${browser.version()} (${path.basename(browserPath)})`,
      checked: ["HTTP assets", "five evidence markers", "event zoom", "play and pause", "keyboard seek", "local navigation",
        "mobile width", "offline file playback", "showcase model and workload receipt values", "no page errors",
        ...(service ? ["live FaultDebug reparse", "live FaultSim firmware run", "locked target selection and fixed-ROM build rejection", "local evidence route", "archived board receipt and rendered counts", "offline UART transport", "live FaultLab benchmark and provisional labels", "raw RTL scheduler evidence and all 18 task wait summaries", "physical Scenario A FIFO and CRC", "physical Scenario B model outputs", "physical Scenario C runtime and recovery", "Scenario D archive, policy counts and FPGA frontier"] : [])],
      rejected_requests: negativeResults, software_sha256: sources, files_sha256: files };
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
