"use strict";

if (location.protocol === "http:") {
  initReport().catch(() => {});
  initWorkspace().catch(() => {});
}

async function initWorkspace() {
  const response = await fetch("/api/workspace");
  if (!response.ok) return;
  const workspace = await response.json();
  const selection = document.getElementById("workspace-target");
  const status = document.getElementById("workspace-status");
  const buildModel = document.getElementById("build-model");
  const startBuild = document.getElementById("start-build");
  document.getElementById("workspace-project").textContent = workspace.project;
  for (const target of workspace.targets) selection.add(new Option(target.id, target.id));
  async function showTarget() {
    const requested = selection.value;
    try {
      const targetResponse = await fetch("/api/targets/" + requested);
      if (!targetResponse.ok) throw new Error();
      const target = await targetResponse.json();
      if (selection.value !== requested) return;
      const canBuild = target.boot_protocol.kind === "uart_crc32";
      buildModel.dataset.targetSupported = String(canBuild);
      startBuild.disabled = !canBuild || buildModel.disabled;
      status.textContent = target.id + " · " + target.hardware_commit.slice(0, 8) +
        (canBuild ? " · 支援 v1 UART 韌體建置" : " · 固定 ROM，停用韌體建置");
    } catch {
      if (selection.value !== requested) return;
      buildModel.dataset.targetSupported = "false";
      startBuild.disabled = true;
      status.textContent = "無法讀取選定的目標契約";
    }
  }
  selection.addEventListener("change", showTarget);
  await showTarget();
  const folders = workspace.workspaces ?? [];
  const folderSelect = document.getElementById("workspace-folder");
  const sourceStatus = document.getElementById("workspace-sources");
  const group = document.createElement("optgroup");
  group.label = "工作區 C 原始檔";
  function showFolder() {
    const folder = folders.find((item) => item.id === folderSelect.value);
    group.replaceChildren(...folder.sources.map((source) =>
      new Option(folder.name + " / " + source.name, "workspace/" + folder.id + "/" + source.name)));
    if (group.children.length && !group.parentNode) buildModel.append(group);
    if (!group.children.length) group.remove();
    sourceStatus.textContent = folder.error ? "無法讀取這個資料夾" : folder.sources.length
      ? folder.sources.length + " 個 C 原始檔可建置：" + folder.sources.map((source) => source.name + "（" + source.bytes + " B）").join("、")
      : "這個資料夾沒有可建置的 C 原始檔";
  }
  if (folders.length) {
    for (const folder of folders) folderSelect.add(new Option(folder.name, folder.id));
    folderSelect.addEventListener("change", showFolder);
    showFolder();
    document.getElementById("workspace-folders").hidden = false;
  }
  document.getElementById("workspace-panel").hidden = false;
}

async function initReport() {
  const response = await fetch("/api/target");
  if (!response.ok) return;
  const target = await response.json();
  const targetText = document.getElementById("report-target");
  const button = document.getElementById("load-report");
  const status = document.getElementById("report-status");
  const result = document.getElementById("report-result");
  const ppa = document.getElementById("load-ppa");
  const ppaStatus = document.getElementById("ppa-status");
  const ppaResult = document.getElementById("ppa-result");
  const sweep = document.getElementById("load-sweep");
  const sweepStatus = document.getElementById("sweep-status");
  const sweepResult = document.getElementById("sweep-result");
  targetText.textContent = target.id + " · " + target.hardware_commit.slice(0, 8) +
    (target.capabilities.arbitrary_board_firmware ? "" : " · 此目標不支援任意韌體上板");
  document.getElementById("report-panel").hidden = false;
  bindScenarioD();
  const scheduler = document.getElementById("load-scheduler");
  const schedulerResult = document.getElementById("scheduler-result");
  const schedulerStatus = document.getElementById("scheduler-status");
  scheduler.addEventListener("click", async () => {
    scheduler.disabled = true;
    schedulerResult.hidden = true;
    schedulerStatus.textContent = "正在核對 RTL 排程紀錄";
    try {
      const request = await fetch("/api/scheduler");
      if (!request.ok) throw new Error();
      const capture = await request.json();
      schedulerResult.textContent = [
        capture.evidence_level + " · 已擷取的 RTL · 就緒期間其他任務的派發次數",
        ...capture.rows.map((row) => [row.mix, row.policy, row.task, "派發 " + row.dispatches,
          "P50 " + row.p50, "P95 " + row.p95, "最大 " + row.max].join(" · ")),
        capture.source,
      ].join("\n");
      schedulerResult.hidden = false;
      schedulerStatus.textContent = "任務等候紀錄核對通過";
    } catch {
      schedulerStatus.textContent = "無法核對任務等候紀錄";
    } finally {
      scheduler.disabled = false;
    }
  });
  const benchmark = document.getElementById("load-benchmark");
  const benchmarkStatus = document.getElementById("benchmark-status");
  const benchmarkResult = document.getElementById("benchmark-result");
  benchmark.addEventListener("click", async () => {
    benchmark.disabled = true;
    benchmarkResult.hidden = true;
    benchmarkStatus.textContent = "正在重算 FaultLab 配對紀錄";
    try {
      const response = await fetch("/api/benchmark");
      if (!response.ok) throw new Error();
      const data = await response.json();
      const format = new Intl.NumberFormat("zh-TW");
      const row = (label, values) => label + "  " +
        ["median", "iqr", "p95"].map((key) => key + " " + format.format(values[key])).join(" · ");
      benchmarkResult.textContent = [
        data.evidence_level + " · " + data.boundary + " · " + data.unit + " · " + data.status,
        "有效配對 " + data.matched_passes + " / " + data.pairs + " · 兩側均為零次暖機",
        row("輪詢", data.matched_baseline),
        row("優先權老化", data.matched_candidate),
        "現有樣本供工程比較，正式效能驗收至少需要 30 個配對和三次暖機。",
        data.source,
      ].join("\n");
      benchmarkResult.hidden = false;
      benchmarkStatus.textContent = "排程比較重算完成";
    } catch {
      benchmarkStatus.textContent = "無法重算排程比較";
    } finally {
      benchmark.disabled = false;
    }
  });
  const transport = document.getElementById("verify-transport");
  const transportStatus = document.getElementById("transport-status");
  const transportResult = document.getElementById("transport-result");
  transport.addEventListener("click", async () => {
    transport.disabled = true;
    transportResult.hidden = true;
    transportStatus.textContent = "正在生成 UART 封包並核對原始 RTL 紀錄";
    try {
      const response = await studioPost("/api/rtl-transport");
      if (!response.ok) throw new Error();
      const receipt = await response.json();
      transportResult.textContent = [
        receipt.target + " · " + receipt.boots + " 次 RTL 開機",
        "UART 封包 SHA-256  " + receipt.uart_sha256,
        "實板部署狀態  " + receipt.board_status,
      ].join("\n");
      transportResult.hidden = false;
      transportStatus.textContent = "RTL UART 封包與收據核對通過";
    } catch {
      transportStatus.textContent = "無法核對 RTL UART 封包與收據";
    } finally {
      transport.disabled = false;
    }
  });
  const physical = document.getElementById("verify-physical-a");
  const physicalStatus = document.getElementById("physical-a-status");
  const physicalResult = document.getElementById("physical-a-result");
  physical.addEventListener("click", async () => {
    physical.disabled = true;
    physicalResult.hidden = true;
    physicalStatus.textContent = "正在核對情境 A 原始板端收據";
    try {
      const response = await fetch("/api/physical-scenario-a");
      if (!response.ok) throw new Error();
      const data = await response.json();
      const hex = (word) => word.toString(16).padStart(8, "0");
      physicalResult.textContent = [
        "PYNQ-Z2 K4_75 · " + data.evidence_level + " · " + data.board.clock_mhz.toFixed(6) + " MHz",
        ...data.fifo.map((row) => "開機 " + (row.boot + 1) + "： " +
          row.entries.map(([tick, word]) => hex(word) + "@" + tick).join(" · ") + " · CRC " + hex(row.crc)),
        "FIFO 依序為兩個 DMA 資料字、DOT4 分數、DMA 完成數。",
        "每次開機首末 FIFO 時戳差 " + data.profile.map((row) => row.fifo_tick_span).join(" / ") + " ticks。",
        "此實板擷取無退休與 MAC 活動計數，實板單步停用。",
        data.run_id,
      ].join("\n");
      physicalResult.hidden = false;
      physicalStatus.textContent = "情境 A 實板輸出核對通過";
    } catch {
      physicalStatus.textContent = "無法核對情境 A 實板收據";
    } finally {
      physical.disabled = false;
    }
  });
  const physicalModels = document.getElementById("verify-physical-b");
  const modelsStatus = document.getElementById("physical-b-status");
  const modelsResult = document.getElementById("physical-b-result");
  physicalModels.addEventListener("click", async () => {
    physicalModels.disabled = true;
    modelsResult.hidden = true;
    modelsStatus.textContent = "正在核對兩份模型的實板收據";
    try {
      const response = await fetch("/api/physical-scenario-b");
      if (!response.ok) throw new Error();
      const data = await response.json();
      modelsResult.textContent = [
        data.target + " · " + data.evidence_level,
        ...data.models.flatMap((model) => [model.model,
          ...model.boots.map((boot, index) => "開機 " + (index + 1) + " · " + boot.words + " 個輸入字 · 分類 " +
            boot.class + " · logits " + boot.logits.join(", ") + " · CRC " + boot.crc.toString(16).padStart(8, "0")),
          model.run_id]),
        "每個模型使用一筆 tune 輸入。",
      ].join("\n");
      modelsResult.hidden = false;
      modelsStatus.textContent = "情境 B 實板模型核對通過";
    } catch {
      modelsStatus.textContent = "無法核對情境 B 實板收據";
    } finally {
      physicalModels.disabled = false;
    }
  });
  const runtime = document.getElementById("verify-physical-c");
  const runtimeStatus = document.getElementById("physical-c-status");
  const runtimeResult = document.getElementById("physical-c-result");
  runtime.addEventListener("click", async () => {
    runtime.disabled = true;
    runtimeResult.hidden = true;
    runtimeStatus.textContent = "正在核對排程與復原的實板收據";
    try {
      const response = await fetch("/api/physical-scenario-c");
      if (!response.ok) throw new Error();
      const data = await response.json();
      const crc = (row) => row.crc.toString(16).padStart(8, "0");
      runtimeResult.textContent = [
        data.target + " · " + data.evidence_level,
        ...data.workload.fifo.map((row, index) => {
          const [speech, bearing, jointSpeech, jointBearing, monitor] = row.entries.map(([, word]) => word);
          return "排程開機 " + (index + 1) + " · 單獨 " + speech + "/" + bearing + " · 交錯 " +
            jointSpeech + "/" + jointBearing + " · 非 AI " + monitor.toLocaleString("zh-TW") + " · CRC " + crc(row);
        }),
        ...data.recovery.fifo.map((row, index) => {
          const [dma, dot4] = row.entries.map(([, word]) => word);
          return "復原開機 " + (index + 1) + " · DMA " + dma + " 字 · DOT4 重送 " + dot4 + " · CRC " + crc(row);
        }),
        data.workload.run_id,
        data.recovery.run_id,
      ].join("\n");
      runtimeResult.hidden = false;
      runtimeStatus.textContent = "情境 C 實板排程與復原核對通過";
    } catch {
      runtimeStatus.textContent = "無法核對情境 C 實板收據";
    } finally {
      runtime.disabled = false;
    }
  });
  const board = document.getElementById("load-board-archive");
  const boardStatus = document.getElementById("board-archive-status");
  const boardResult = document.getElementById("board-archive-result");
  board.addEventListener("click", async () => {
    board.disabled = true;
    boardResult.hidden = true;
    boardStatus.textContent = "正在核對本機封存收據";
    try {
      const response = await fetch("/api/archived-board-report");
      if (!response.ok) throw new Error();
      const audit = await response.json();
      const format = (value) => value.toLocaleString("zh-TW");
      boardResult.textContent = [
        audit.board + " · G8 研究韌體 · " + audit.upstream_commit.slice(0, 8),
        "不同的留出視窗  " + format(audit.normal.distinct_windows),
        "長跑  " + format(audit.sustained.wall_seconds) + " 秒 · " + format(audit.sustained.windows) + " 次推論",
        "重播  " + format(audit.replays) + " 次",
        "分類不一致  " + format(audit.class_mismatches) + " · logits 不一致  " + format(audit.logit_mismatches),
        "執行紀錄  " + audit.run_id,
      ].join("\n");
      boardResult.hidden = false;
      boardStatus.textContent = "封存實板收據核對通過";
    } catch {
      boardStatus.textContent = "無法核對封存實板收據";
    } finally {
      board.disabled = false;
    }
  });
  sweep.addEventListener("click", async () => {
    sweep.disabled = true;
    sweepResult.hidden = true;
    sweepStatus.textContent = "正在核對合成收據";
    try {
      const response = await fetch("/api/sweep");
      if (!response.ok) throw new Error();
      const audit = await response.json();
      sweepResult.textContent = [
        "PicoRV32 核心合成 · " + audit.part + " · " + audit.period_ns + " ns 約束",
        ...audit.rows.map((row) => row.id + "  " + row.lut_count.toLocaleString("en-US") + " LUT  ·  設定時間餘裕 " +
          row.setup_slack_ns.toFixed(3) + " ns" + (row.pareto ? "  ·  Pareto" : "")),
        "執行紀錄  " + audit.source,
      ].join("\n");
      sweepResult.hidden = false;
      sweepStatus.textContent = "FPGA 合成紀錄核對通過";
    } catch {
      sweepStatus.textContent = "無法核對 FPGA 設計探索結果";
    } finally {
      sweep.disabled = false;
    }
  });
  button.addEventListener("click", async () => {
    button.disabled = true;
    result.hidden = true;
    status.textContent = "正在重算原始 RTL 紀錄";
    try {
      const response = await studioPost("/api/rtl-report");
      if (!response.ok) throw new Error();
      const { tasks, profile } = await response.json();
      result.textContent = [
        "排程  " + tasks.policy,
        ...tasks.classifier_tasks.map((task) => task.task + "  單獨推論 " + task.standalone_inputs +
          " 次  ·  交錯推論 " + task.joint_inputs + " 次"),
        "每次開機的非 AI 任務派發  " + tasks.non_ai_dispatches_per_boot,
        ...profile.boots.map((boot, index) => "開機 " + (index + 1) + "  " +
          (boot.marker_interval_cycles ?? "未量測") + " cycles（GPIO 量測區間）  ·  DOT4 寫入 " +
          boot.word_transactions_full_firmware.dot4_writes + " 筆（全韌體）"),
        "CPI 與 MAC 活動率  " + (profile.boots.every((boot) => boot.cpi === null && boot.mac_active_utilization === null)
          ? "未量測" : "見原始報表"),
        "執行紀錄  " + profile.run_id,
      ].join("\n");
      result.hidden = false;
      status.textContent = "RTL 報表核對通過";
    } catch {
      status.textContent = "無法重算 RTL 報表";
    } finally {
      button.disabled = false;
    }
  });
  ppa.addEventListener("click", async () => {
    ppa.disabled = true;
    ppaResult.hidden = true;
    ppaStatus.textContent = "正在核對釘選報表";
    try {
      const response = await studioPost("/api/ppa");
      if (response.status === 409) {
        ppaStatus.textContent = "本機服務未指定硬體儲存庫";
        return;
      }
      if (!response.ok) throw new Error();
      const audit = await response.json();
      ppaResult.textContent = [
        "來源  歷史報告 · " + audit.rows + " 個欄位",
        "Die 面積  H0 " + (audit.die_area_um2.H0 / 1e6).toFixed(3) +
          " mm²  ·  H1 " + (audit.die_area_um2.H1 / 1e6).toFixed(3) + " mm²",
        "比較條件  " + audit.clock_MHz + " MHz  ·  " + audit.sram_macros + " 顆 SRAM",
      ].join("\n");
      ppaResult.hidden = false;
      ppaStatus.textContent = "歷史 PPA 核對通過";
    } catch {
      ppaStatus.textContent = "無法核對歷史 PPA";
    } finally {
      ppa.disabled = false;
    }
  });
}

function bindScenarioD() {
  const button = document.getElementById("load-scenario-d");
  const status = document.getElementById("scenario-d-status");
  const result = document.getElementById("scenario-d-result");
  const setRows = (id, rows) => {
    const body = document.getElementById(id);
    body.replaceChildren();
    for (const [label, ...values] of rows) {
      const row = body.insertRow();
      const heading = document.createElement("th");
      heading.scope = "row";
      heading.textContent = label;
      row.append(heading);
      for (const value of values) row.insertCell().textContent = value;
    }
  };
  button.addEventListener("click", async () => {
    button.disabled = true;
    result.hidden = true;
    status.textContent = "正在核對情境 D 收據";
    try {
      const response = await fetch("/api/scenario-d");
      if (!response.ok) throw new Error("Scenario D receipt check failed");
      const { policy, fpga, g10, g10_board: board, g10b } = await response.json();
      setRows("scenario-d-policy", Object.entries(policy.schemes).map(([scheme, evidence]) => [
        scheme, evidence.head_cycles.ALWAYS_FULL, evidence.head_cycles.CERT_FULL,
        evidence.head_cycles.FIXED_CLASS, evidence.early_exits
      ]));
      setRows("scenario-d-frontier", fpga.frontier.map((id) => [id, ...fpga.valid[id]]));
      document.getElementById("scenario-d-fpga-note").textContent =
        `${fpga.total} 個候選中有 ${Object.keys(fpga.valid).length} 個符合原比較條件。語音延遲由佈線頻率與週期推算。`;
      document.getElementById("scenario-d-g10-source").textContent =
        `硬體提交 ${g10.hardware_commit} · ${g10.evidence_level} 模擬 · 主語音格另有實板量測`;
      const statuses = Object.entries(g10.status_counts).map(([name, count]) => `${name} ${count}`);
      document.getElementById("scenario-d-g10-counts").textContent =
        `共 ${g10.records} 筆紀錄 · ${statuses.join(" · ")}`;
      document.getElementById("scenario-d-g10-pairs").textContent =
        `核對 ${g10.pairs_checked} 組配對比較。${g10.pairs_matched_exactly} 組的中位數與信賴區間完全一致，${g10.pairs_without_numeric_result} 組無數值。`;
      const { key, n_ok } = g10.rows.R01.pair;
      document.getElementById("scenario-d-g10-cell").textContent =
        `主語音組 ${key[2]} · hop ${key[3]} · ${n_ok} 位配對說話者 · L2 週期比`;
      const verdict = { SUPPORTED: "支持", NOT_SUPPORTED: "不支持", INDETERMINATE: "未定" };
      // Ratios are shown to four decimal places; the receipt keeps the full values.
      const fixed4 = (value) => Number(value).toFixed(4);
      setRows("scenario-d-g10-rows", ["R01", "R02", "R03", "R04", "R05"].map((id) => {
        if (id === "R04") {
          const r04 = g10.r04;
          return [`${id} 利用率與 Pareto`,
            `${verdict[r04.verdict]}（利用率${verdict[r04.utilization_verdict]}，Pareto ${verdict[r04.pareto_verdict]}）`,
            fixed4(r04.fed_utilization), "未提供"];
        }
        const { pair, verdict: label } = g10.rows[id];
        return [`${id} ${pair.key[0]}／${pair.key[1]}`, verdict[label], fixed4(pair.median), pair.ci95.map(fixed4).join(" 至 ")];
      }));
      document.getElementById("scenario-d-g10-mac").textContent =
        `R05 每個 hop 的 MAC 次數中位數 · B6 ${g10.mac_per_hop.B6} · B10 ${g10.mac_per_hop.B10}`;
      document.getElementById("scenario-d-g10-board").textContent =
        `實板（${board.board} ${board.build}，${board.cell.model}，hop ${board.cell.hop}，硬體提交 ${board.hardware_commit}）· ` +
        `B10、B7、B6 各 ${board.hops.B10}、${board.hops.B7}、${board.hops.B6} 個 hop 全部正確 · ` +
        `B10、B7 實板 L2 與 SIM 相同 ${board.sim_l2_equal.B10}、${board.sim_l2_equal.B7} 個 hop · ` +
        `B7／B10 中位數 ${board.pair.median.toFixed(4)}（95% 信賴區間 ${board.pair.ci95.map((v) => v.toFixed(4)).join(" 至 ")}），R03 ${verdict[board.r03]} · B6 的 L2 受主機餵資料限制，只檢查正確性`;
      const percent = (value) => (100 * value).toFixed(2) + "%";
      document.getElementById("scenario-d-g10b-source").textContent =
        `硬體提交 ${g10b.hardware_commit}（SIM）與 ${g10b.board_commit}（上板工具）· ${g10b.records} 筆紀錄全部 OK · ${g10b.units} 位配對病人 · ecg5_flat · hop 32`;
      const acc = g10b.accuracy;
      document.getElementById("scenario-d-g10b-accuracy").textContent =
        `${acc.dataset} fold 10：${acc.records} 筆、${acc.patients} 位病人、${acc.windows} 個窗口 · 五類（${acc.classes.join("、")}）` +
        `· INT8 準確率 ${percent(acc.int8_acc)}（病人 bootstrap 95% 信賴區間 ${acc.ci95.map(percent).join(" 至 ")}）· macro-F1 ${acc.macro_f1.toFixed(4)}`;
      const lowest = Object.entries(acc.confusion).map(([model, matrix]) => {
        const head = document.getElementById(`scenario-d-g10b-confusion-${model}-head`);
        const titles = document.createElement("tr");
        for (const title of ["實際＼預測", ...acc.classes, "召回率"]) {
          const cell = document.createElement("th");
          cell.scope = "col";
          cell.textContent = title;
          titles.append(cell);
        }
        head.replaceChildren(titles);
        const totals = matrix.map((row) => row.reduce((sum, count) => sum + count, 0));
        const recall = matrix.map((row, i) => row[i] / totals[i]);
        setRows(`scenario-d-g10b-confusion-${model}`,
          matrix.map((row, i) => [acc.classes[i], ...row, percent(recall[i])]));
        const worst = recall.indexOf(Math.min(...recall));
        return `${model} 是 ${acc.classes[worst]}（${totals[worst]} 個窗口答對 ${matrix[worst][worst]} 個）`;
      });
      document.getElementById("scenario-d-g10b-recall").textContent =
        `列是標註類別，欄是預測類別，單位為窗口。召回率最低的類別：${lowest.join("，")}。整體準確率看不出這個弱點。`;
      setRows("scenario-d-g10b-rows", ["G10b-R", "G10b-J"].map((id) => {
        const { pair, verdict: label } = g10b.rows[id];
        return [`${id} ${pair.key[0]}／${pair.key[1]}`, verdict[label], fixed4(pair.median), pair.ci95.map(fixed4).join(" 至 ")];
      }));
      const b = g10b.board;
      document.getElementById("scenario-d-g10b-board").textContent =
        `實板（PYNQ-Z2 K4_50，${b.fclk0_mhz} MHz）· B10、B7、B6 各 ${b.hops.B10}、${b.hops.B7}、${b.hops.B6} 個 hop 全部正確 · ` +
        `B10、B7 實板 L2 與 SIM 相同 ${b.sim_l2_equal.B10}、${b.sim_l2_equal.B7} 個 hop · B7／B10 實板中位數 ${fixed4(b.pair.median)}，${verdict[b.pair.verdict]}`;
      document.getElementById("scenario-d-g10b-x").textContent =
        `G10b-X 實板正確性：fold 10 全部 ${b.x.records} 筆、${b.x.hops_checked} 個 hop、${b.x.distinct_full_windows} 個完整窗口 · ` +
        `類別不一致 ${b.x.class_mismatches}、logit 不一致 ${b.x.logit_mismatches} · ${verdict[b.x.verdict]}`;
      const o = g10b.overhead;
      document.getElementById("scenario-d-g10b-overhead").textContent =
        `LAB11 開銷紀錄：心電圖 ${o.ecg_cells} 格、${o.ecg_hops} 個 hop 與語音補充 ${o.speech_cells} 格都有逐作業 L1、各記憶體區讀寫量與堆疊高峰，報告的 ${o.report_values} 個數字重算一致`;
      document.getElementById("scenario-d-sources").textContent =
        `G6 收據 ${policy.run} · G7 收據 ${fpga.run} · G10 收據 ${g10.run} · G10 實板收據 ${board.run} · ` +
        `G10b 收據 ${g10b.runs.sim}、${g10b.runs.accuracy}、${g10b.runs.board}、${g10b.runs.overhead}`;
      result.hidden = false;
      status.textContent = "情境 D 收據核對通過";
    } catch {
      status.textContent = "無法核對情境 D 收據";
    } finally {
      button.disabled = false;
    }
  });

  {
    const button = document.getElementById("load-release");
    const status = document.getElementById("release-status");
    const result = document.getElementById("release-result");
    const names = { board: "實板見證", target: "2.0 目標契約", h2: "核心 H2 身分", matrix: "驗收矩陣" };
    const states = { PARTIAL: "部分完成", NOT_RUN: "未執行", BLOCKED: "受阻", STALE: "過期", FAIL: "失敗",
      PHYSICAL_ATTESTATION_REQUIRED: "尚未回答", PHYSICAL_ATTESTATION_OUTDATED: "見證後又新增實板執行",
      PHYSICAL_ATTESTATION_INVALID: "見證紀錄無效", SPECIFICATION_NOT_CHECKED: "未核對規格" };
    button.addEventListener("click", async () => {
      button.disabled = true;
      result.hidden = true;
      status.textContent = "核對驗收表與收據，第一次可能要一分鐘…";
      try {
        const response = await fetch("/api/release");
        if (!response.ok) throw new Error("release report rejected");
        const report = await response.json();
        const { E, O } = report.status_counts;
        const sum = (counts) => Object.values(counts).reduce((total, count) => total + count, 0);
        document.getElementById("release-counts").textContent =
          `必驗 ${sum(E)} 項中 ${E.PASS ?? 0} 項通過 · 選配 ${sum(O)} 項中 ${O.PASS ?? 0} 項通過、${O.REJECTED_OPTIONAL ?? 0} 項不採用 · 核對 ${report.evidence_receipts_verified} 份收據`;
        setRows("release-rows", Object.entries(report.explanation).map(([id, item]) => {
          const [, who, what] = item.waiting_on.match(/^([^:]+): (.+)$/su) ?? [null, "未註明", item.waiting_on];
          return [names[id] ?? id, states[item.blocker] ?? item.blocker, who, what];
        }));
        result.hidden = false;
        status.textContent = report.status === "RELEASE_CANDIDATE" ? "可列為發行候選，等 owner 核准"
          : `還不能發行，${Object.keys(report.explanation).length} 項未完成`;
      } catch {
        status.textContent = "無法核對發行進度";
      } finally {
        button.disabled = false;
      }
    });
  }
}
