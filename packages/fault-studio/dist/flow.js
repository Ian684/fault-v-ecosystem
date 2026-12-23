"use strict";
// From a trained network to the board. The page shows the report of `fv v2 check`. The local service makes it; without the service
// the browser itself runs the bearing alarm (flow-worker.js).

const get = (id) => document.getElementById(id);
const count = new Intl.NumberFormat("zh-TW").format;
const NAMES = { normal: "正常", outer_race: "外環損傷", inner_race: "內環損傷" };
const COLORS = ["#7be2ca", "#ffd27f", "#ff9b8a", "#9cc4ff", "#d3b3ff", "#c5e478"];
const STEPS = { import: "讀取模型", compile: "編譯", time: "計算最慢時間", proof: "證明", replay: "播放範例資料" };
let session, flow, report, timer, frame = 0;

const named = (name) => NAMES[name] ?? name;
const ms = (value) => (value < 10 ? value.toPrecision(3) : value.toFixed(1)) + " ms";

async function post(route, body) {
  return fetch(route, { method: "POST", body, headers: { "X-FaultStudio-Session": session.session_token } });
}

/** Starts a job, waits for its end and returns its record. */
async function finished(route, body) {
  const queued = await post(route, body);
  let job = await queued.json().catch(() => ({}));
  if (queued.status === 409) return { status: "failed", detail: "另一個工作還在執行，請稍後再試。" };
  if (!queued.ok) return { status: "failed", detail: job.error ?? "本機服務不接受這個要求。" };
  get("cancel").onclick = () => post("/api/builds/" + job.id + "/cancel").catch(() => {});
  while (job.status === "running") {
    await new Promise((resolve) => setTimeout(resolve, 300));
    job = await (await fetch("/api/builds/" + job.id)).json();
  }
  return job;
}

function card(id, good, answer, text, share) {
  const box = get(id);
  box.dataset.good = good;
  box.querySelector(".answer").textContent = answer;
  box.querySelector(".secondary-text").textContent = text;
  const gauge = box.querySelector(".gauge");
  if (gauge) {
    gauge.hidden = share === undefined;
    gauge.firstElementChild.style.width = Math.max(1, Math.min(100, 100 * (share ?? 0))) + "%";
  }
}

function show(data) {
  report = data;
  const { fits, time, proof, replay, import: imported } = report;
  const seen = imported.comparison;
  get("result").hidden = false;
  if (fits.fits) {
    card("fits", true, "放得下", "模型用 " + count(fits.used_bytes) + " bytes，晶片有 " + count(fits.capacity_bytes) + " bytes。",
      fits.used_bytes / fits.capacity_bytes);
  } else {
    const [need, room] = fits.reason.match(/needs (\d+) B of (\d+) B/).slice(1).map(Number);
    card("fits", false, "放不下", need > room ? "模型要 " + count(need) + " bytes，晶片只有 " + count(room) + " bytes。"
      : "總量夠，但有一層找不到連續的空間（" + fits.reason + "）。", need / room);
  }
  card("same", seen.same_class / seen.windows >= 0.95, count(seen.same_class) + " / " + count(seen.windows) + " 個判斷相同",
    "和原本的模型比較。" + (seen.correct ? "有標籤的資料：原本答對 " + count(seen.correct.file) + " 個，轉成 8 位元後答對 " +
      count(seen.correct.int8) + " 個。" : ""));
  if (time) {
    const sensor = time.sensor;
    if (time.result === "BOUNDED") {
      card("in-time", sensor.in_time, sensor.in_time ? "來得及" : "來不及", "最慢 " + ms(time.longest_ms.hop) + "，每 " + ms(sensor.hop_ms) +
        " 要回答一次。感測器最快可到每秒 " + count(sensor.highest_sample_rate) + " 個樣本。", sensor.load_percent / 100);
    } else {
      card("in-time", false, "算不出上限", "這個模型的最慢時間無法確定（" + time.reason + "）。");
    }
    card("proof", proof.result === "PROVEN", proof.result === "PROVEN" ? "每種輸入都一樣" : "沒有證明成功", proof.result === "PROVEN"
      ? "已證明：任何 " + count(proof.samples) + " 個連續樣本，程式算出的每個數字都與 8 位元模型相同。前提是 FaultSim 的處理器模型正確。" : proof.reason ?? "");
  } else {
    card("in-time", false, "還不知道", "要先放得下，才能計算時間。");
    card("proof", false, "還不知道", "要先放得下，才能證明。");
  }
  get("verdict").textContent = report.ready ? "可以上晶片。" : !fits.fits ? "放不下，請縮小模型。"
    : time.result === "BOUNDED" && !time.sensor.in_time ? "來不及，請縮小模型或增加每次回答的樣本數。" : "還不能保證，原因在下方。";
  get("verdict").dataset.good = report.ready;
  get("replay").hidden = get("board").hidden = !replay;
  if (!replay) return;
  const seconds = replay.samples.length / report.sample_rate;
  get("replay-text").textContent = replay.windows.length + " 段範例資料接成一條 " + seconds.toFixed(2) + " 秒的訊號，在 FaultSim 上執行，每 " +
    count(report.hop) + " 個樣本回答一次。" + (replay.correct === null ? "" : "每段收完時答對 " + replay.correct + " / " + replay.windows.length + "。") +
    "剛換段時，模型看到的還是前後兩段的混合。";
  stop();
  frame = replay.hops.length;
  draw();
}

// ----- the example windows as one stream
function draw() {
  const canvas = get("stream"), box = canvas.getBoundingClientRect(), scale = devicePixelRatio || 1;
  const { samples, hops, truth, windows } = report.replay;
  if (!box.width) return;
  canvas.width = box.width * scale;
  canvas.height = box.height * scale;
  const context = canvas.getContext("2d");
  context.scale(scale, scale);
  const left = 78, width = box.width - left - 12, middle = 92, height = 74;
  const x = (sample) => left + width * sample / samples.length;
  const until = frame * report.hop;
  context.font = '13px "Segoe UI", "Noto Sans TC", sans-serif';
  context.fillStyle = "#adbdcf";
  context.textBaseline = "middle";
  context.fillText("訊號", 12, middle);
  if (truth) context.fillText("實際狀態", 12, 193);
  context.fillText("模型判斷", 12, truth ? 229 : 211);
  context.strokeStyle = "#8fb4d8";
  context.beginPath();
  const columns = Math.floor(width);
  for (let column = 0; column < columns; column += 1) {
    const from = Math.floor(column * samples.length / columns), to = Math.max(from + 1, Math.floor((column + 1) * samples.length / columns));
    if (to > until) break;
    let low = 127, high = -128;
    for (let i = from; i < to; i += 1) {
      low = Math.min(low, samples[i]);
      high = Math.max(high, samples[i]);
    }
    context.moveTo(left + column + 0.5, middle - high * height / 128 - 0.5);
    context.lineTo(left + column + 0.5, middle - low * height / 128 + 0.5);
  }
  context.stroke();
  const strip = (from, to, kind, y) => {
    context.fillStyle = COLORS[kind % COLORS.length];
    context.fillRect(x(from), y, Math.max(1, x(to) - x(from) - 1), 24);
  };
  if (truth) truth.forEach((kind, i) => strip(i * report.window, Math.min((i + 1) * report.window, samples.length), kind, 181));
  hops.slice(0, frame).forEach((hop, i) => strip(i * report.hop, (i + 1) * report.hop, hop.class, truth ? 217 : 199));
  let at = left;
  report.classes.forEach((name, kind) => {
    context.fillStyle = COLORS[kind % COLORS.length];
    context.fillRect(at, 262, 12, 12);
    context.fillStyle = "#f2f7fd";
    context.fillText(named(name), at + 18, 269);
    at += 36 + context.measureText(named(name)).width;
  });
  const hop = hops[frame - 1];
  get("moment").textContent = "時間 " + (1000 * until / report.sample_rate).toFixed(0) + " ms";
  get("now").textContent = !hop ? "" : named(report.classes[hop.class]) + (timer ? "" : " · 這次計算 " + ms(hop.cycles / report.time.clock_mhz / 1000));
}

function stop() {
  clearInterval(timer);
  timer = undefined;
  get("play").textContent = "播放";
}

get("play").addEventListener("click", () => {
  if (timer) {
    stop();
    draw();
    return;
  }
  if (frame >= report.replay.hops.length) frame = 0;
  get("play").textContent = "暫停";
  timer = setInterval(() => {                              // ten times slower than the sensor, and never longer than 20 seconds
    frame += 1;
    if (frame >= report.replay.hops.length) stop();
    draw();
  }, Math.min(10000 * report.hop / report.sample_rate, 20000 / report.replay.hops.length));
  draw();
});
addEventListener("resize", () => report?.replay && draw());

// ----- the local service
async function check(body, name) {
  const buttons = document.querySelectorAll("#choice button, #run-board");
  buttons.forEach((button) => { button.disabled = true; });
  stop();
  get("result").hidden = true;
  get("progress").hidden = false;
  get("cancel").hidden = false;
  get("status").textContent = "正在檢查" + name + "，小模型大約 5 秒";
  try {
    const job = await finished("/api/flow", JSON.stringify(body));
    if (job.status !== "passed") {
      get("status").textContent = { cancelled: "已取消。", timed_out: "超過時間限制，已停止。" }[job.status] ??
        (job.step ? "停在「" + (STEPS[job.step] ?? job.step) + "」：" : "") + (job.detail || job.error);
      return;
    }
    flow = job.id;
    get("progress").hidden = true;
    show(job.report);
    get("files").replaceChildren(...Object.keys(job.artifacts).map((file) => {
      const link = document.createElement("a");
      link.textContent = file.split("/").at(-1);
      link.href = "/api/builds/" + job.id + "/" + file;
      link.download = "";
      return link;
    }));
    get("run-board").hidden = !session.board_session;
    get("board-status").textContent = session.board_session ? "同一份程式和資料送到實板，開機執行兩次。"
      : "目前沒有連上實板。開啟實板連線後重新啟動服務，這裡會出現執行按鈕。";
    get("verdict").scrollIntoView({ block: "start" });
  } catch {
    get("status").textContent = "無法連線到本機服務。";
  } finally {
    get("cancel").hidden = true;
    buttons.forEach((button) => { button.disabled = false; });
  }
}

async function base64(file) {
  const url = await new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result);
    reader.onerror = reject;
    reader.readAsDataURL(file);
  });
  return url.slice(url.indexOf(",") + 1);
}

get("example").addEventListener("click", () => check({ example: true }, "軸承異常警報"));
get("own").addEventListener("submit", async (event) => {
  event.preventDefault();
  const [model] = get("model").files, [data] = get("windows").files;
  if (model.size + data.size > 46 << 20) {
    get("progress").hidden = false;
    get("status").textContent = "兩個檔案合計不能超過 46 MB。";
    return;
  }
  check({ model: await base64(model), data: await base64(data), suffix: data.name.toLowerCase().slice(-4),
    classes: get("classes").value.trim().replaceAll("，", ","), sample_rate: Number(get("rate").value),
    hop: get("hop").value ? Number(get("hop").value) : null }, model.name);
});
get("run-board").addEventListener("click", async () => {
  const button = get("run-board"), status = get("board-status");
  button.disabled = true;
  status.textContent = "正在送上實板";
  try {
    const job = await finished("/api/flow/" + flow + "/board");
    const board = job.board;
    status.textContent = job.status !== "passed" ? "實板執行失敗：" + (job.detail || job.error)
      : board.verdict !== "PASS" ? "實板的結果與模型不同。"
        : "兩次開機，每次 " + count(board.answers) + " 個答案，每個數字都與模型相同。含等候資料，兩次回答最多相隔 " +
          ms(Math.max(...board.boots.map((boot) => boot.longest_ms))) + "，期限是 " + ms(board.boots[0].hop_ms) + "。整條訊號比感測器快 " +
          Math.min(...board.boots.map((boot) => boot.times_faster_than_the_sensor)) + " 倍處理完。";
  } catch {
    status.textContent = "無法連線到本機服務。";
  } finally {
    button.disabled = false;
  }
});

// ----- without the service: the bearing alarm in this browser
async function inBrowser() {
  const waiting = new Map(), worker = new Worker("flow-worker.js", { type: "module" }), button = get("run-machine");
  let last = 0;
  worker.onmessage = ({ data }) => {
    const [resolve, reject] = waiting.get(data.id);
    waiting.delete(data.id);
    if (data.error) reject(new Error(data.error));
    else resolve(data.answer);
  };
  worker.onerror = (error) => {
    for (const [, reject] of waiting.values()) reject(new Error(error.message));
    waiting.clear();
  };
  const ask = (name, ...args) => new Promise((resolve, reject) => {
    last += 1;
    waiting.set(last, [resolve, reject]);
    worker.postMessage({ id: last, name, args });
  });
  const text = () => {
    get("strength-text").textContent = get("kind").value === "normal" ? "—" : Number(get("strength").value).toFixed(2) + " g";
    get("turns-text").textContent = get("turns").value;
    get("strength").disabled = get("kind").value === "normal";
  };
  const play = () => ask("replay", get("kind").value, Number(get("strength").value), Number(get("turns").value), Math.floor(Math.random() * 2 ** 31));
  get("machine").addEventListener("input", text);
  text();
  get("place").textContent = "在你的瀏覽器執行";
  get("intro").textContent = "用一個軸承異常警報試試看，不必安裝。要檢查自己的模型，請下載原始碼，在自己的電腦上開啟同一頁。";
  get("notice").hidden = true;
  get("machine").hidden = false;
  get("progress").hidden = false;
  get("cancel").hidden = true;
  button.disabled = true;
  let base;
  const step = async (label, work) => {
    get("status").textContent = label;
    return work();
  };
  const run = async () => {
    stop();
    button.disabled = true;
    get("progress").hidden = false;
    try {
      base ??= await step("第一次要下載 Python（約 10 MB），請稍候", () => ask("start"));
      const replay = await step("正在執行晶片的指令", play);
      const { time, proof } = base.done ? base : {
        time: await step("正在計算每一種輸入的最慢時間", () => ask("time")),
        proof: await step("正在證明每一種輸入的答案", () => ask("proof")),
      };
      base = { ...base, time, proof, done: true };
      get("progress").hidden = true;
      show({ ...base, replay });
      get("replay-text").textContent = get("replay-text").textContent.replace("段範例資料", "段振動訊號") + "時間上限和證明適用於每一種輸入，換訊號不必重算。";
      get("board-status").textContent = "同一個執行檔在 2026-12-23 上過 PYNQ‑Z2：兩次開機，每次 60 個答案，每個數字都與模型相同。";
      const link = document.createElement("a");
      link.href = "https://github.com/Ian684/fault-v-ecosystem/tree/main/evidence/flow-board-20261223T144654Z-523e3cd7";
      link.textContent = "實板紀錄";
      get("files").replaceChildren(link);
    } catch (error) {
      get("status").textContent = "沒有完成：" + error.message;
    } finally {
      button.disabled = false;
    }
  };
  get("machine").addEventListener("submit", (event) => {
    event.preventDefault();
    run();
  });
  run();
}

(async () => {
  try {
    if (!location.protocol.startsWith("http")) throw new Error();
    session = await (await fetch("/api/health")).json();
    if (session.service !== "faultstudio-local") throw new Error();
    get("notice").hidden = true;
    get("choice").hidden = false;
  } catch {
    if (location.protocol.startsWith("http") && (await fetch("flow-tools.zip", { method: "HEAD" })).ok) inBrowser();
    else get("notice").textContent = "這一頁需要本機服務。啟動方式寫在 packages/fault-studio/README.md。";
  }
})();
