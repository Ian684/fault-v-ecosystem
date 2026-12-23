"use strict";

// FaultSim halt causes. ecall (8) and ebreak (9) are the normal ends of a program.
const HALTS = { 1: "不合法的指令", 2: "跳到未對齊的位址", 3: "跳到程式以外的位址", 4: "讀取未對齊的位址",
  5: "寫入未對齊的位址", 6: "不能讀取的位址", 7: "不能寫入的位址" };

if (location.protocol === "http:") {
  initBuild().catch(() => {});
  initV2().catch(() => {});
}

async function initV2() {
  if (!(await studioSession())?.compiler_jobs) return;
  const get = (id) => document.getElementById(id);
  const target = get("v2-target");
  const count = new Intl.NumberFormat("zh-TW").format;
  const load = async (path) => {
    const response = await fetch(path);
    if (!response.ok) throw new Error();
    return response.json();
  };
  const show = async () => {
    const wanted = target.value;
    const current = () => target.value === wanted;
    const suffix = wanted && "/" + wanted;
    get("v2-cases").replaceChildren();
    get("v2-summary").textContent = get("v2-notes").textContent = "";
    get("v2-status").textContent = "正在核對收據";
    try {
      const [report, profile] = await Promise.all([load("/api/v2" + suffix), load("/api/v2-profile" + suffix)]);
      if (!current()) return;
      if (!wanted) {
        target.replaceChildren(...report.targets.map((ident) => new Option(ident)));
        target.value = report.target;
      }
      get("v2-status").textContent = report.target + " · " + report.status;
      get("v2-summary").textContent = "證據等級 " + report.evidence_level + "，實板 " + report.board.passed + "/" + report.board.total +
        " 通過，時脈 " + profile.clock_mhz.toFixed(1) + " MHz，hardware " + report.hardware_commit.slice(0, 12);
      const boardText = (name) => {
        const cell = report.board.cases[name];
        if (!cell) return "—";
        return cell.boots.map((v) => v === true ? "符合" : v === false ? "不符" : String(v)).join(" / ") + "（" + cell.verdict + "）";
      };
      const cycles = (name) => {
        const { rtl_boot0: rtl, boots } = profile.cases[name];
        return [rtl, boots[0]].map((boot) => count(boot.cycles_per_hop.median)).join(" / ");
      };
      setRows("v2-cases", [
        ["SDK 使用者 C", "—", report.sdk.boots.map((ok) => ok ? "符合" : "不符").join(" / "), boardText("sdk"), "—"],
        ...report.nn.cases.map((item) => [item.case, item.variant, item.matching.join(" / ") + " of " + item.hops,
          boardText(item.case), cycles(item.case)]),
        ...Object.entries(report.os.cases).map(([name, verdict]) => ["FaultOS " + name, "—", verdict, boardText(name), "—"]),
      ]);
      get("v2-notes").textContent = "RTL 突變 " + report.mutations.killed + "/" + report.mutations.total + " 被抓到。" +
        report.os.job_hal + "。週期取第一次開機；實板的間隔含等候主機送資料，網路比主機快時會比 RTL 大。";
    } catch {
      if (current()) get("v2-status").textContent = "收據核對失敗";
    }
  };
  target.addEventListener("change", show);
  get("v2-panel").hidden = false;
  await show();
}

async function initBuild() {
  if (!(await studioSession())?.compiler_jobs) return;
  const get = (id) => document.getElementById(id);
  const panel = get("build-panel");
  const start = get("start-build");
  const cancel = get("cancel-build");
  const debug = get("debug-build");
  const simulate = get("simulate-build");
  const status = get("build-status");
  const summary = get("build-result");
  const graph = get("build-graph");
  const detail = get("debug-result");
  const links = get("build-links");
  const model = get("build-model");
  const tools = get("check-tools");
  const toolsStatus = get("tools-status");
  let prefix;
  panel.hidden = false;
  tools.addEventListener("click", async () => {
    tools.disabled = true;
    toolsStatus.textContent = "正在檢查本機工具";
    try {
      const response = await studioPost("/api/doctor");
      if (!response.ok) throw new Error();
      const { gcc, git, compiler_requirements: requirements } = await response.json();
      toolsStatus.textContent = [gcc ? "RISC-V GCC 可用" : "找不到 RISC-V GCC", git ? "Git 可用" : "找不到 Git",
        requirements ? "ONNX " + requirements.onnx + " · NumPy " + requirements.numpy : "無法載入 ONNX 與 NumPy"].join(" · ");
    } catch {
      toolsStatus.textContent = "無法完成本機工具檢查";
    } finally {
      tools.disabled = false;
    }
  });
  get("build-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    if (model.dataset.targetSupported === "false") return;
    start.disabled = true;
    model.disabled = true;
    debug.hidden = true;
    simulate.hidden = true;
    summary.hidden = true;
    graph.hidden = true;
    graph.replaceChildren();
    detail.hidden = true;
    links.replaceChildren();
    status.textContent = "FaultCC 編譯中";
    try {
      const queued = await studioPost("/api/build/" + model.value);
      if (queued.status === 409) {
        status.textContent = "已有編譯工作正在執行";
        return;
      }
      if (!queued.ok) throw new Error();
      let result = await queued.json();
      prefix = "/api/builds/" + result.id;
      cancel.disabled = false;
      cancel.hidden = false;
      while (result.status === "running") {
        await new Promise((resolve) => setTimeout(resolve, 350));
        const response = await fetch(prefix);
        if (!response.ok) throw new Error();
        result = await response.json();
      }
      status.textContent = { passed: "FaultSim 驗證通過", timed_out: "編譯逾時", cancelled: "編譯已取消",
        failed: "編譯或驗證失敗" }[result.status];
      if (result.error === "SDK build failed") status.textContent = "SDK 拒絕這份 C 原始檔";
      if (result.detail) {
        summary.textContent = result.detail;
        summary.hidden = false;
      }
      if (result.status !== "passed") return;
      const workspaceSource = result.verification_scope === "SDK_WORKSPACE_SOURCE";
      const runtime = result.verification_scope === "FAULTOS_SIM";
      const sdkOnly = result.verification_scope !== "FaultSim";
      const v2 = result.verification_scope?.startsWith("V2_");
      const engine = result.verification_scope === "ENGINE_FAULTSIM";
      for (const node of result.graph ?? []) {
        const stage = document.createElement("li");
        const title = document.createElement("strong");
        const edge = document.createElement("code");
        title.textContent = node.op;
        edge.textContent = node.inputs.join(" + ") + " → " + node.output;
        stage.append(title, edge);
        graph.append(stage);
      }
      graph.hidden = sdkOnly;
      const sections = "ELF  " + Object.entries(result.sections ?? {}).map(([name, size]) => name + " " + size + " B").join(" / ");
      if (sdkOnly) status.textContent = runtime ? "FaultOS 韌體已建置並通過 FaultSim" : "SDK 套件已建置並核對";
      if (engine) status.textContent = "完整模型已建置，FaultSim 的答案與週期數和 RTL 紀錄相同";
      if (v2) status.textContent = result.verification_scope === "V2_SDK_FAULTSIM"
        ? "2.0 韌體已建置，FaultSim 輸出與 RTL 驗證過的 oracle 相同" : "2.0 模型已編譯，與 RTL 驗證過的版本相同";
      const count = new Intl.NumberFormat("zh-TW").format;
      const v2Summary = result.verification_scope === "V2_SDK_FAULTSIM" ? [
        "目標  " + result.target + "（" + result.target_status + "）",
        "ISA  " + result.march + "  ·  Zmmul 指令 " + result.zmmul_instructions,
        "IMEM " + result.imem_words + " words  ·  DMEM " + result.dmem_words + " words",
        "FaultSim 輸出  " + result.outputs + " words  ·  退休指令 " + result.retired,
        "oracle SHA-256  " + result.oracle_sha256,
        "RTL 收據  " + result.rtl_receipt,
      ] : result.verification_scope === "V2_COMPILE" ? [
        "目標  " + result.target + "（" + result.target_status + "）",
        "模型  " + result.network + "  ·  hop " + result.hop + "  ·  韌體 " + result.variant,
        "類別  " + result.classes.join(" / "),
        "IMEM  " + result.imem_words + " words",
        "降階模型 SHA-256  " + result.lowered_sha256,
        "RTL 每 hop 比對  " + result.rtl_hops_matching.join(" / ") + " of " + result.rtl_hops + "  ·  " + result.rtl_receipt,
        "對每一種輸入的證明  " + result.proof.result + "  ·  任何 " + result.proof.hops + " 個 hop（" + count(result.proof.samples) +
          " 個樣本）的輸入，每個輸出字都與模型相同（FaultSim 的處理器與序列器模型）",
        "輸出格式  " + result.output_record,
        "實板 bundle  " + (result.board.bundle_matches_board_run ? "與實板執行的 bundle 相同" : "與實板 bundle 不同") + "  ·  " + result.board.run,
        "實板紀錄匯入  " + result.board.ingest_verdict + "  ·  兩次開機 " + result.board.boots.map((b) => b.matches_expected && b.counters_agree ? "相符" : "不符").join(" / ") + "（" + result.board.evidence_level + "）",
      ] : null;
      const sdkSummary = v2 ? v2Summary : engine ? [
        "答案  " + result.answer + "  ·  logits " + result.logits.join(" / "),
        "週期  " + count(result.cycles) + "（網路 " + count(result.network_cycles) + "，讀入樣本 " + count(result.lab_input_cycles) +
          "）  ·  25 MHz 下 " + (result.cycles / 25000).toFixed(1) + " ms",
        ...Object.entries(result.functions).slice(0, 4).map(([name, cycles]) =>
          "  " + name + "  " + (100 * cycles / result.cycles).toFixed(1) + "%"),
        "RTL 紀錄  " + result.rtl_boots + " 次開機  ·  " + result.rtl_receipt,
        "不用引擎時  " + count(result.cpu_cycles) + " 週期（" + result.cpu_backend + "，RTL）  ·  現在快 " +
          (result.cpu_cycles / result.cycles).toFixed(1) + " 倍",
        sections,
        "套件 SHA-256  " + result.package_sha256,
      ] : runtime ? [
        "排程策略  " + result.policy + "  ·  負載 " + result.mix,
        "每模型推論  語音 " + result.inputs_per_model.speech + " / 軸承 " + result.inputs_per_model.bearing,
        "模型 SHA-256  " + result.models_sha256,
        "套件 SHA-256  " + result.package_sha256,
        "退休指令  " + result.retired,
        "DMA／DOT4 事件  " + result.accelerator_events,
        "UART 完成標記  " + result.uart,
        "執行紀錄  " + result.receipt,
      ] : workspaceSource ? [
        "工作區原始檔  " + result.source,
        "C 來源 SHA-256  " + result.source_sha256,
        "套件 SHA-256  " + result.package_sha256,
      ] : result.verification_scope === "SDK_SOURCE" ? [
        "C 來源 SHA-256  " + result.source_sha256,
        "套件 SHA-256  " + result.package_sha256,
      ] : sdkOnly ? [
        "環形緩衝區  " + result.workspace.rings + " bytes",
        "暫存權重  " + result.workspace.staged_weights + " bytes",
        sections,
        "套件 SHA-256  " + result.package_sha256,
      ] : null;
      summary.textContent = (sdkSummary ?? [
        "工作區  " + result.workspace.peak_bytes + " bytes",
        ...Object.entries(result.workspace.tensors).map(([name, tensor]) =>
          "  " + name + "  offset " + tensor.offset + " B  ·  " + tensor.bytes + " B" +
          "  ·  ops " + tensor.first_use + "–" + tensor.last_use),
        sections,
        "核對輸出  " + result.comparisons,
        "退休指令  " + result.retired,
        "執行紀錄  " + result.receipt,
      ]).join("\n");
      summary.hidden = false;
      for (const name of Object.keys(result.artifacts)) {
        const link = document.createElement("a");
        link.textContent = name.split("/").at(-1);
        link.href = prefix + "/" + name;
        link.download = "";
        links.append(link);
      }
      debug.hidden = sdkOnly || v2;
      simulate.hidden = result.verification_scope !== "SDK_SOURCE" && !workspaceSource;
    } catch {
      status.textContent = "無法讀取本機編譯結果";
    } finally {
      cancel.hidden = true;
      start.disabled = model.dataset.targetSupported === "false";
      model.disabled = false;
    }
  });
  cancel.addEventListener("click", async () => {
    cancel.disabled = true;
    try {
      const response = await studioPost(prefix + "/cancel");
      if (!response.ok && response.status !== 409) throw new Error();
    } catch {
      cancel.disabled = false;
    }
  });
  simulate.addEventListener("click", async () => {
    simulate.disabled = true;
    detail.hidden = false;
    detail.textContent = "FaultSim 執行中";
    try {
      const response = await studioPost(prefix + "/simulate");
      if (!response.ok) throw new Error();
      const { result, max_steps: limit } = await response.json();
      if (result === null) {
        detail.textContent = "執行 " + limit + " 條指令後程式還沒有結束";
        return;
      }
      const hex = (value) => "0x" + value.toString(16).toUpperCase().padStart(8, "0");
      const [cause, pc, address] = result.halt;
      const { program_status: code = "未寫入", gpio_out: gpio = "未寫入", uart_data: uart } = result.output;
      detail.textContent = [
        "FaultSim · 這份建置的韌體",
        "程式狀態 " + code + " · GPIO " + gpio + " · UART " + (uart === undefined ? "未寫入"
          : uart > 32 && uart < 127 ? String.fromCharCode(uart) : hex(uart)),
        ...(HALTS[cause] ? ["停在 PC " + hex(pc) + "：" + HALTS[cause] + (cause > 1 ? " " + hex(address) : "")] : []),
        result.retirements + " 條退休指令 · " + result.dma_transactions.length + " 筆 DMA 交易",
      ].join("\n");
    } catch {
      detail.textContent = "無法執行這份韌體";
    } finally {
      simulate.disabled = false;
    }
  });
  debug.addEventListener("click", async () => {
    start.disabled = true;
    debug.disabled = true;
    detail.textContent = "FaultDebug 執行中";
    detail.hidden = false;
    try {
      const response = await fetch(prefix + "/debug");
      if (!response.ok) throw new Error();
      const data = await response.json();
      const hex = (value) => "0x" + value.toString(16).toUpperCase().padStart(8, "0");
      const [, stopped, registers, assembly, memory, stepped, history] = data.results;
      const registerLines = [];
      for (let index = 0; index < registers.registers.length; index += 4) {
        registerLines.push(registers.registers.slice(index, index + 4)
          .map((value, offset) => "x" + (index + offset) + "=" + hex(value)).join("  "));
      }
      detail.textContent = [
        "main  " + hex(stopped.pc) + "  " + stopped.reason,
        ...registerLines,
        ...assembly.instructions.map((item) => hex(item.pc) + "  " + item.from_listing),
        hex(memory.address) + "  " + memory.bytes.map((byte) => byte === null ? "??" :
          byte.toString(16).padStart(2, "0")).join(" "),
        "單步後 PC  " + hex(stepped.pc),
        "近期指令  " + history.commits.slice(-4).map((entry) => hex(entry.pc)).join("  "),
      ].join("\n");
    } catch {
      detail.textContent = "無法讀取除錯結果";
    } finally {
      debug.disabled = false;
      start.disabled = model.dataset.targetSupported === "false";
    }
  });
}
