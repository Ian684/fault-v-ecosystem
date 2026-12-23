"use strict";

let studioHealth;
function studioSession() {
  studioHealth ??= fetch("/api/health").then((response) => response.ok && response.json());
  return studioHealth;
}

async function studioPost(route) {
  const session = await studioSession();
  return fetch(route, { method: "POST", headers: { "X-FaultStudio-Session": session.session_token } });
}

const data = window.FAULT_V_DEMO;
const archive = { wave: data.wave, runtime: data.runtime_receipt, models: data.model_integration_receipt,
  workload: data.workload_integration_receipt, ...data.compiler.receipts, ...data.v2.receipts };
for (const node of document.querySelectorAll("[data-link]")) {
  node.href = "../../../evidence/" + archive[node.dataset.link] + "/receipt.json";
}
for (const node of document.querySelectorAll("[data-value]")) {
  const value = data[node.dataset.value] ?? data.compiler[node.dataset.value] ?? data.v2[node.dataset.value];
  node.textContent = typeof value === "string" ? value : new Intl.NumberFormat("zh-TW").format(value);
}

const canvas = document.getElementById("waveform");
const context = canvas.getContext("2d");
const maximum = data.snapshot.last_time_fs;
const tracks = [
  { key: "boot_error", label: "CRC ERROR", color: "#ffd27f" },
  { key: "running", label: "RUNNING", color: "#7be2ca" },
  { key: "gpio_out", label: "GPIO OUT", color: "#87baff" },
  { key: "debug_status", label: "STATUS", color: "#beadfa" },
].map((track) => ({
  ...track,
  points: data.snapshot.changes.filter((change) => change.signal.endsWith("." + track.key)),
}));
const ms = (value) => (value / 1e12).toFixed(3);
const timeAt = (points, current) => points.findLast((point) => point.time_fs <= current)?.value ?? "x";
const level = (value) => /[xz]/u.test(value) ? 0.5 : value.includes("1") ? 1 : 0;

const stages = [];
for (const point of data.snapshot.changes) {
  if (point.signal.endsWith(".boot_error") && point.value === "1") {
    stages.push({ label: "CRC 拒絕", time: point.time_fs, error: true });
  }
  if (point.signal.endsWith(".running") && point.value === "1") {
    stages.push({ label: "UART 載入完成", time: point.time_fs });
  }
  if (point.signal.endsWith(".debug_status") && !/[xz]/u.test(point.value) && (parseInt(point.value, 2) & 4)) {
    stages.push({ label: "RTL 執行完成", time: point.time_fs });
  }
}

function renderTrace(current, playhead, zoom = false) {
  const width = canvas.clientWidth;
  const height = canvas.clientHeight;
  const dpr = window.devicePixelRatio || 1;
  if (canvas.width !== Math.round(width * dpr) || canvas.height !== Math.round(height * dpr)) {
    canvas.width = Math.round(width * dpr);
    canvas.height = Math.round(height * dpr);
  }
  context.setTransform(dpr, 0, 0, dpr, 0, 0);
  context.clearRect(0, 0, width, height);
  const left = width < 440 ? 76 : 105;
  const right = width - 16;
  const top = 22;
  const bottom = height - 25;
  const trackHeight = (bottom - top) / tracks.length;
  const span = zoom ? 0.65e12 : maximum;
  const start = zoom ? Math.min(Math.max(0, current - span / 2), maximum - span) : 0;
  const end = start + span;
  const x = (time) => left + (time - start) / span * (right - left);
  const ticks = zoom ? [start, start + span / 3, start + 2 * span / 3, end] : [0, 50e12, 100e12, 150e12];
  context.font = "12px Consolas, monospace";
  context.fillStyle = "#a9bbc9";
  for (const time of ticks) {
    const xpos = x(time);
    context.strokeStyle = "#26394d";
    context.beginPath();
    context.moveTo(xpos, top);
    context.lineTo(xpos, bottom);
    context.stroke();
    context.textAlign = time === start ? "left" : "right";
    context.fillText((zoom ? (time / 1e12).toFixed(2) : time / 1e12) + " ms", xpos, height - 8);
  }
  context.textAlign = "left";
  for (const [i, item] of tracks.entries()) {
    const low = top + trackHeight * (i + 0.74);
    const y = (value) => low - level(value) * trackHeight * 0.42;
    context.fillStyle = item.color;
    context.fillText(item.label, 9, low - 5);
    context.strokeStyle = "#243447";
    context.lineWidth = 1;
    context.beginPath();
    context.moveTo(left, low + 7);
    context.lineTo(right, low + 7);
    context.stroke();
    let state = timeAt(item.points, start);
    context.strokeStyle = item.color;
    context.lineWidth = 1.8;
    context.beginPath();
    context.moveTo(left, y(state));
    for (const point of item.points) {
      if (point.time_fs < start || point.time_fs > end) continue;
      context.lineTo(x(point.time_fs), y(state));
      state = point.value;
      context.lineTo(x(point.time_fs), y(state));
    }
    context.lineTo(right, y(state));
    context.stroke();
  }
  if (playhead) {
    const cursor = x(current);
    context.fillStyle = "rgba(10, 17, 27, .43)";
    context.fillRect(cursor, top, right - cursor, bottom - top);
    context.strokeStyle = "#f0f7ff";
    context.lineWidth = 1.5;
    context.beginPath();
    context.moveTo(cursor, top);
    context.lineTo(cursor, bottom);
    context.stroke();
  }
}

if (document.body.dataset.page === "showcase") {
  const render = () => renderTrace(maximum, false);
  new ResizeObserver(render).observe(canvas);
} else {
  const play = document.getElementById("play");
  const reset = document.getElementById("reset");
  const zoom = document.getElementById("zoom");
  const range = document.getElementById("position");
  const clock = document.getElementById("clock");
  const eventList = document.getElementById("milestones");
  const gpio = document.getElementById("gpio");
  const debug = document.getElementById("debug");
  const reparse = document.getElementById("reparse");
  const reparseState = document.getElementById("reparse-state");
  const simPanel = document.getElementById("simulation");
  const simulate = document.getElementById("run-sim");
  const simResult = document.getElementById("sim-result");
  document.getElementById("trace-pin").textContent = data.target + " / " + data.hardware.slice(0, 8);
  let current = 0;
  let frame = 0;
  let active = false;

  const buttons = stages.map((stage) => {
    const item = document.createElement("li");
    const button = document.createElement("button");
    button.className = stage.error ? "event error" : "event";
    const title = document.createElement("span");
    const timestamp = document.createElement("time");
    title.textContent = stage.label;
    timestamp.textContent = ms(stage.time) + " ms";
    button.append(title, timestamp);
    button.addEventListener("click", () => {
      pause();
      seek(stage.time);
    });
    item.append(button);
    eventList.append(item);
    return button;
  });

  function seek(time) {
    current = Math.max(0, Math.min(maximum, time));
    range.value = Math.round(current / maximum * 1000);
    clock.value = ms(current) + " ms";
    gpio.textContent = timeAt(tracks[2].points, current);
    const status = timeAt(tracks[3].points, current);
    debug.textContent = /[xz]/u.test(status) ? "未知" : "0x" + parseInt(status, 2).toString(16).toUpperCase();
    const selected = stages.findLastIndex((stage) => stage.time <= current);
    buttons.forEach((button, index) => button.classList.toggle("active", selected === index));
    renderTrace(current, true, zoom.getAttribute("aria-pressed") === "true");
  }

  function pause() {
    active = false;
    cancelAnimationFrame(frame);
    play.textContent = "播放";
  }

  play.addEventListener("click", () => {
    if (active) {
      pause();
      return;
    }
    if (current >= maximum) seek(0);
    const start = performance.now();
    const from = current;
    active = true;
    play.textContent = "暫停";
    const animate = (now) => {
      seek(from + (now - start) * maximum / 9500);
      if (current >= maximum) pause();
      else if (active) frame = requestAnimationFrame(animate);
    };
    frame = requestAnimationFrame(animate);
  });
  reset.addEventListener("click", () => {
    pause();
    seek(0);
  });
  zoom.addEventListener("click", () => {
    zoom.setAttribute("aria-pressed", zoom.getAttribute("aria-pressed") === "false");
    seek(current);
  });
  range.addEventListener("input", () => {
    pause();
    seek(Number(range.value) / 1000 * maximum);
  });
  new ResizeObserver(() => seek(current)).observe(canvas);
  seek(0);
  if (location.protocol === "http:") {
    studioSession().then((service) => {
      if (service?.service === "faultstudio-local" && service.waveform_check) {
        reparse.hidden = false;
        simPanel.hidden = false;
      }
    }).catch(() => {});
  }
  reparse.addEventListener("click", async () => {
    reparse.disabled = true;
    reparseState.textContent = "驗證中";
    try {
      const response = await studioPost("/api/verify-waveform");
      reparseState.textContent = response.ok && (await response.json()).verified ? "FaultDebug 驗證通過" : "波形驗證失敗";
    } catch {
      reparseState.textContent = "無法連線到本機服務";
    } finally {
      reparse.disabled = false;
    }
  });
  simulate.addEventListener("click", async () => {
    simulate.disabled = true;
    simResult.textContent = "FaultSim 執行中";
    try {
      const response = await studioPost("/api/run-simulator");
      const result = await response.json();
      simResult.textContent = response.ok && result.verified
        ? `FaultSim 完成 · ${result.retirements} 條退休指令 · ${result.dma_transactions} 筆 DMA 交易`
        : "FaultSim 執行失敗";
    } catch {
      simResult.textContent = "無法連線到本機服務";
    } finally {
      simulate.disabled = false;
    }
  });
}
