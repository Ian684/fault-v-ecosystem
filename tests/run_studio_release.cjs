"use strict";
// Usage: node tests/run_studio_release.cjs PYTHON PLAYWRIGHT_CORE CHROMIUM SPEC
// 1. The release panel must match the ledger as read here, with and without the frozen specification.
// 2. Every 2.0 number on the showcase page is recomputed here from the archived receipts, online and from disk.

const assert = require("node:assert/strict");
const { execFileSync, spawn } = require("node:child_process");
const { createHash, randomBytes } = require("node:crypto");
const { once } = require("node:events");
const fs = require("node:fs/promises");
const path = require("node:path");
const { createInterface } = require("node:readline");
const { pathToFileURL } = require("node:url");

const root = path.resolve(__dirname, "..");
const [python, playwright, executablePath, spec] = process.argv.slice(2);
const hash = (bytes) => createHash("sha256").update(bytes).digest("hex");
const receiptOf = async (run) => JSON.parse(await fs.readFile(path.join(root, "evidence", run, "receipt.json"), "utf8"));
const LEDGER = `
import csv, json
from pathlib import Path
rows = list(csv.DictReader(open("docs/acceptance/ACCEPTANCE.csv", encoding="utf-8", newline="")))
# The owner's attestation is up to date when it lists every board run that the table cites, with the same hash.
lock = Path("contracts/board_attestation.lock.json")
listed = json.loads(Path("evidence", json.loads(lock.read_bytes())["attestation"]["run_id"], "receipt.json").read_bytes())["runs"] if lock.exists() else {}
cited = {run: digest for r in rows for run, digest in zip(r["evidence_ids"].split(), r["artifact_hashes"].split())}
board = {run: digest for run, digest in cited.items()
         if json.loads(Path("evidence", run, "receipt.json").read_bytes()).get("evidence_level") in ("BOARD", "BOARD_MEASURED")}
print(json.dumps({"attested": bool(board) and all(listed.get(run) == digest for run, digest in board.items()), "rows":
    [[r["id"], r["tier"], r["status"], r["limitations"].rsplit("Waiting on: ", 1)[-1]] for r in rows]}))
`;

async function start(extra) {
  const child = spawn(python, ["-B", "packages/fault-studio/serve.py", "--port", "0", ...extra],
    { cwd: root, stdio: ["ignore", "pipe", "ignore"] });
  const [line] = await Promise.race([once(createInterface({ input: child.stdout }), "line"),
    once(child, "close").then(() => { throw new Error("the service did not start"); })]);
  return { child, url: String(line) };
}

async function expectedShowcase() {
  const board = await receiptOf("k7-v2-board-20261223T105430Z-f9d0459b");
  const g8 = await receiptOf("k8-g8-board-audit-20261207T035848Z-d94c4f0d");
  const g10 = await receiptOf("k8-g10-board-audit-20261212T145559Z-e9875c7f");
  const g10b = await receiptOf("k8-g10b-board-audit-20261221T130748Z-0c4e47f1");
  const accuracy = await receiptOf("k5-g10b-accuracy-20261221T123512Z-29503649");
  const sim = JSON.parse(await fs.readFile(path.join(root, "evidence/k5-g10b-audit-20261221T111136Z-1d95988b/receipt.json"), "utf8"));
  const engine = (await receiptOf("v1-timed-rtl-20261222T222454Z-73c72555")).networks;
  const { models } = await receiptOf("k8-scenario-b-audit-20261210T035958Z-8e1892f5");
  const [before] = (await receiptOf(models.kws10_primary_flat.firmware_run)).kernel_cycles;
  const proof = await receiptOf("prove-v2-20261223T100411Z-535533c4");
  return { board, g8, g10, g10b, accuracy, sim, engine, before, proof };
}

async function main() {
  const { chromium } = require(path.resolve(playwright));
  const id = "k6-studio-release-" + new Date().toISOString().replace(/[-:]|\.\d+/gu, "") + "-" + randomBytes(4).toString("hex");
  const folder = path.join(root, "evidence", id);
  await fs.mkdir(folder);
  const receipt = { run_id: id, exit: 1, evidence_level: "HOST", checked: [], software_sha256: {}, files_sha256: {} };
  const checked = (name) => receipt.checked.push(name);
  const services = [];
  let browser;
  try {
    for (const name of ["packages/fault-studio/serve.py", "packages/fault-studio/refresh_demo.py", "packages/fault-lab/release_check.py",
      ...["index.html", "showcase.html", "report.js", "studio.js", "evidence.js", "style.css", "scenario-d.webp"].map((n) => "packages/fault-studio/dist/" + n),
      "tests/run_studio_release.cjs"]) {
      receipt.software_sha256[name] = hash(await fs.readFile(path.join(root, name)));
    }
    const { attested, rows: ledger } = JSON.parse(execFileSync(python, ["-B", "-c", LEDGER], { cwd: root, encoding: "utf8" }));
    const count = (tier, status) => ledger.filter((r) => r[1] === tier && (!status || r[2] === status)).length;
    const open = ledger.filter((r) => r[1] === "E" && r[2] !== "PASS");
    services.push(...await Promise.all([start([]), start(["--spec", spec])]));
    browser = await chromium.launch({ executablePath });
    const errors = [];
    const newPage = async (options) => {
      const page = await browser.newPage(options);
      page.on("pageerror", (error) => errors.push(String(error)));
      return page;
    };
    for (const [i, withSpec] of [false, true].entries()) {
      const page = await newPage({ viewport: { width: 1280, height: 900 } });
      await page.goto(services[i].url);
      await page.locator("#load-release").click();
      await page.locator("#release-result").waitFor({ timeout: 180000 });
      const rows = await page.locator("#release-rows tr").evaluateAll((list) => list.map((tr) => [...tr.children].map((c) => c.textContent)));
      const wanted = [...open.map((r) => r[0]), ...(attested ? [] : ["實板見證"]), ...(withSpec ? [] : ["驗收矩陣"])];
      assert.deepEqual(rows.map((r) => r[0]), wanted);
      open.forEach((r, k) => assert.equal(`${rows[k][2]}: ${rows[k][3]}`, r[3]));
      const text = await page.locator("#release-counts").textContent();
      assert.ok(text.startsWith(`必驗 ${count("E")} 項中 ${count("E", "PASS")} 項通過 · 選配 ${count("O")} 項中 ${count("O", "PASS")} 項通過、${count("O", "REJECTED_OPTIONAL")} 項不採用`), text);
      assert.equal(await page.locator("#release-status").textContent(),
        wanted.length ? `還不能發行，${wanted.length} 項未完成` : "可列為發行候選，結案由 owner 核准");
      if (withSpec) await page.locator("#release-title").locator("xpath=ancestor::section").screenshot({ path: path.join(folder, "release.png") });
      checked(`release panel ${withSpec ? "with" : "without"} the specification: ${wanted.length} open items`);
      await page.close();
    }

    const { board, g8, g10, g10b, accuracy, sim, engine, before, proof } = await expectedShowcase();
    const format = (n) => new Intl.NumberFormat("zh-TW").format(n);
    const [speech] = engine.kws10_primary_flat.windows;
    const flips = proof.flips;
    const cases = Object.values(board.cases);
    const model = accuracy.models.ecg5_flat;
    const matrix = model.confusion_matrix;
    const hyp = accuracy.classes ? accuracy.classes.indexOf("HYP") : 4;
    const total = matrix.flat().reduce((a, b) => a + b, 0);
    const verdict = { SUPPORTED: "成立", NOT_SUPPORTED: "不成立" };
    const wanted = {
      v2_cases: `${cases.filter((c) => c.verdict === "PASS").length}／${cases.length}`,
      g8_windows: format(g8.normal.distinct_windows), g8_minutes: String(Math.floor(g8.sustained.wall_seconds / 60)),
      g8_mismatches: String(g8.class_mismatches + g8.logit_mismatches),
      g10_hops: format(["B10", "B7", "B6"].reduce((a, b) => a + g10.configs[b].hops_exact, 0)),
      g10_ratio: g10.pair_B7_over_B10.median.toFixed(3), g10_r03: verdict[g10.r03_on_board],
      ecg_accuracy: (100 * matrix.reduce((a, row, i) => a + row[i], 0) / total).toFixed(1) + "%",
      ecg_hyp: `${matrix[hyp][hyp]}／${matrix[hyp].reduce((a, b) => a + b, 0)}`,
      ecg_joint: g10b.pair_B7_over_B10_board.median.toFixed(3),
      speech_before: format(before), speech_cycles: format(speech), speech_faster: (before / speech).toFixed(1),
      speech_seconds: (speech / 25e6).toFixed(3),
      proof_records: String(proof.records.filter((r) => r.result === "PROVEN").length),
      proof_flips: String(flips.DIFFERS + flips.NOT_PROVEN + flips.PROVEN), proof_differs: String(flips.DIFFERS),
      proof_undecided: String(flips.NOT_PROVEN), proof_unaffected: String(flips.PROVEN),
    };
    receipt.showcase = wanted;
    const front = await newPage();
    await front.goto(services[0].url);
    assert.equal(await front.locator('[data-value="bearing_cycles"]').textContent(), format(engine.pu3_gap.windows[0]));
    await front.close();
    const raw = JSON.stringify([g10b, sim]);
    for (const [where, url] of [["service", services[0].url + "showcase.html"],
      ["disk", pathToFileURL(path.join(root, "packages/fault-studio/dist/showcase.html")).href]]) {
      const page = await newPage({ viewport: { width: 1280, height: 900 } });
      await page.goto(url);
      for (const [key, value] of Object.entries(wanted)) {
        assert.equal(await page.locator(`[data-value="${key}"]`).textContent(), value, key);
      }
      for (const key of ["ecg_windows", "ecg_records"]) {
        const shown = (await page.locator(`[data-value="${key}"]`).textContent()).replaceAll(",", "");
        assert.ok(new RegExp(`:${shown}[,}]`, "u").test(raw), `${key} ${shown} is not in the audit receipts`);
      }
      const empty = await page.locator("[data-value]").evaluateAll((list) => list.filter((n) => !n.textContent || /NaN|undefined/u.test(n.textContent)).length);
      assert.equal(empty, 0);
      const image = page.locator(".recording img");
      assert.equal(await image.isVisible(), false);
      await page.locator(".recording summary").press("Enter");
      await image.evaluate((node) => node.decode());
      assert.deepEqual(await image.evaluate((node) => [node.naturalWidth, node.naturalHeight]), [1200, 800]);
      if (where === "service") {
        await page.screenshot({ path: path.join(folder, "showcase.png"), fullPage: true });
        for (const link of await page.locator("a[data-link]").all()) {
          const reply = await page.request.get(await link.evaluate((a) => a.href));
          assert.equal(reply.status(), 200);
          assert.equal((await reply.json()).exit, 0);
        }
      }
      checked(`showcase values and recording from ${where}`);
      await page.close();
    }
    const movie = await fs.readFile(path.join(root, "packages/fault-studio/dist/scenario-d.webp"));
    const recording = await receiptOf("k6-studio-recording-20261222T065504Z-bf7b9d0e");
    assert.equal(hash(movie), recording.files_sha256["scenario-d.webp"]);
    checked("recording bytes match their receipt");
    assert.deepEqual(errors, []);
    receipt.exit = 0;
  } catch (error) {
    receipt.error = String(error).slice(0, 2000);
    process.exitCode = 1;
  } finally {
    if (browser) await browser.close();
    for (const { child } of services) child.kill();
    for (const name of await fs.readdir(folder)) receipt.files_sha256[name] = hash(await fs.readFile(path.join(folder, name)));
    await fs.writeFile(path.join(folder, "receipt.json"), JSON.stringify(receipt, null, 2) + "\n");
    console.log(id, receipt.exit ? receipt.error : receipt.checked.join("; "));
  }
}

main();
