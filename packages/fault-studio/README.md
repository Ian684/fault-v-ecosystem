# FaultStudio

Open `dist/showcase.html` for the local project showcase, or `dist/index.html` for the waveform workbench. Both pages work from disk. The replay uses captured ASIC RTL waveforms and includes play, pause, seek, numbered time in milliseconds, event zoom, and links to the verified receipts.

## From a trained network to the board

The page `flow.html` (**放上你的模型**) takes an ONNX file with example windows and the sample rate of the sensor, or the bearing alarm of `examples/`. It answers in about five seconds for a small network: does it fit, is it always in time, how many answers change, and is the image proven. Then it plays the example windows with the answers of the network. The page runs `fv v2 check`; uploaded files stay in `.tooling`.

With an open board session (`FV_BOARD_RELAY` and `FV_BOARD_RELAY_DIR` set, [RUNBOOK](../../docs/RUNBOOK.md)) the page also runs the same image on the PYNQ-Z2 and compares every word. `node tests/run_studio_flow.cjs SERVICE_PYTHON COMPILER_PYTHON BROWSER` checks the page. [Receipt with the board](../../evidence/k6-studio-flow-20261223T145204Z-89eea707/receipt.json)

### Online demo

`python packages/fault-studio/build_site.py OUTPUT_DIR` writes the bearing alarm as a website for any web server. The visitor chooses the state of the bearing, and the browser runs the chip's program, the time bound and the proof with Pyodide; there is no server program. It is public at https://ian684.github.io/fault-v-ecosystem/. `node tests/run_studio_site.cjs PYTHON BROWSER [PUBLIC_URL]` checks a local build or the published site. [ADR 0061](../../docs/adr/0061-one-stop-flow.md)

## Waveforms and evidence

To enable a live verification call, start the loopback service in a Python environment with the pinned FaultDebug requirements installed.

```sh
python -m pip install -r packages/fault-debug/requirements.txt
python -B packages/fault-studio/serve.py --port 8766
```

Open `http://127.0.0.1:8766/` and select **重新驗證波形**. The service verifies the source VCD hash, calls the FaultDebug waveform CLI and checks the result against the verified snapshot. Select **執行 FaultSim** to run the pinned SDK sample and inspect its retirement and DMA counts. The service exposes the selected demo receipts and static files. The site can be regenerated from pinned evidence with `python -B packages/fault-studio/refresh_demo.py`.

The browser test covers desktop and mobile layouts, offline access, playback, zoom, navigation, verification against the local backend and 11 rejected requests. The full K6 workflow and final release checklist are tracked under UI01–UI06. [Edge QA receipt](../../evidence/k6-studio-demo-20261204T103507Z-bf7e79f8/receipt.json)

For compiler and PPA workflows, use `--compiler-python` with the interpreter that has the [FaultCC requirements](../fault-cc/requirements.txt) installed. The builds use the local SDK cross-toolchain. `--hardware` enables the historical PPA audit through the hardware checkout.

The compiler panel can build the pinned complete speech and Paderborn GAP ONNX networks. It displays the memory plan and links to the verified deployment manifest, C, ELF, map, firmware package and UART boot frame. Full-network builds use the recorded tune windows that are archived with the RTL runs, so a clean checkout is enough. The panel reports SDK build verification for these networks. Its main breakpoint and FaultSim controls apply to classifier-head jobs.

The two **DOT4 引擎** entries compile the same networks for the streaming DOT4 engine ([ADR 0054](../../docs/adr/0054-engine-backend-and-clocked-faultsim.md)) and run the package on FaultSim's clock. The job passes only if the package hash, all logits and the cycle count equal those of the two RTL boots. The panel shows the answer, the cycles with the time at 25 MHz, the share of each function and the RTL cycles of the earlier backend. No board has run these packages.

Pass `--workspace FOLDER` (repeatable, up to 16) to allow C sources from your own folders. The workspace panel lists each folder's top-level `.c` files of at most 64 KiB; links, subfolders and other files are not offered. Pick a folder, choose its file in **建置項目** and build: the service reads the file once, builds that snapshot with `fv firmware build` and offers **執行這份韌體** to run it in FaultSim. If the C does not compile, the panel shows the compiler's message. A program that faults shows where and why it stopped, and one that is still running after 100,000 instructions is reported as such.

Select **情境 C 的 FaultOS 多任務韌體** to build the two-classifier and non-AI FaultOS application with `fv os build` and run it in FaultSim; the summary shows the policy, mix, package hash, retirements and the UART completion marker. Start the service with `.tooling/fault-debug-env/Scripts/python.exe`, which carries the pinned pyvcd used by the waveform check.

The two **2.0** entries build the Zmmul example and the Paderborn GAP network for `fv2-pynq-k4_75` and compare them with the versions that ran in RTL and on the board. The network job also proves its image with `fv v2 prove` ([ADR 0051](../../docs/adr/0051-proof-for-every-input.md)): every input stream of 35 hops gives the words of the model. The proof rests on FaultSim's processor and sequencer models. It takes about six seconds and can be downloaded as `proof.json`.

The 2.0 panel shows the RTL and board results of either locked target. **2.0 目標** switches between `fv2-pynq-k4_75` and `fv2-pynq-h2t-k4_62`. The last column has the median cycles per hop on the RTL and on the board. The board waits for its host to deliver input, so its intervals are longer wherever the network is faster than the host. `node tests/run_studio_v2.cjs SERVICE_PYTHON COMPILER_PYTHON BROWSER` recomputes every cell from the receipts and raw records.

Select **情境 A 的 C 韌體** to build the pinned C example with the local SDK and download its source, ELF, map and firmware package. Select **執行這份韌體** to run the exact build in FaultSim and inspect its observed GPIO, UART and program status.

For local API calls that start work or cancel a job, fetch the current token from `GET /api/health` and send it in the `X-FaultStudio-Session` header. Use the same loopback origin. Restarting the service invalidates the token.

The workspace panel lists the verified v1 ASIC and FPGA contracts. ASIC builds use the UART loader. The fixed-ROM FPGA selection disables the build control. The service reads the contracts from its local ecosystem checkout.

```powershell
python -B packages/fault-studio/serve.py --port 8766 --compiler-python .tooling/fault-cc-env/Scripts/python.exe --hardware ../Fault_V2_Diamond/fault-v
```

The workbench can compile and debug the supplied speech and Paderborn classification heads, export hash-checked artifacts and recalculate an archived RTL task report. Use **檢查本機工具** to check SDK GCC, Git and the compiler interpreter's ONNX/NumPy imports. **取消編譯** stops the active build and disables access to its artifacts. Build and debug jobs use FaultSim. The activity and PPA panels identify their archived sources. [Browser results](../../docs/acceptance/K6_REPORT.md)

Select **核對情境 D 研究證據** for the G6 head-cycle medians, G7 FPGA Pareto frontier and G10 SIM and primary speech cell board recomputes. The local service verifies the pinned receipts and artifacts before displaying results. The panel marks the disjoint G6 windows and the derived G7 latency. [G6/G7 Chromium receipt](../../evidence/k6-studio-demo-20261207T103123Z-eff86fe6/receipt.json) · [G10 Chromium receipt](../../evidence/k6-studio-g10-20261212T171923Z-41396cbc/receipt.json)

The same panel also shows G10b (O07, PTB-XL ECG): G10b-R/J verdicts and statistics, fold-10 INT8 accuracy, the K4_50 board pair, G10b-X coverage (2,198 records, 274,750 windows, 0 mismatches) and the LAB11 overhead coverage. It includes the 5x5 confusion matrices of both models with per-class recall; both almost never recognise HYP (0 and 8 of 392 windows). All values come from the four pinned audit receipts, which the service cross-checks. [G10b Chromium receipt](../../evidence/k6-studio-g10b-20261222T065511Z-bd3be377/receipt.json) (first attempt k6-studio-g10b-20261222T062416Z-fc1270c6 failed on a spacing difference and is kept)

Select **核對發行進度** to recompute the release state from the ledger and evidence: how many required rows pass, and for each blocker who it waits for. Start the service with `--spec` and the frozen specification to check the acceptance matrix itself as well; without it the panel always keeps that item open. The first check after a restart can take a minute because the evidence files have to be read from disk. `node tests/run_studio_release.cjs PYTHON PLAYWRIGHT_CORE CHROMIUM SPEC` checks this panel and every 2.0 number on the showcase page.

`node tests/run_studio_a11y.cjs PYTHON PLAYWRIGHT_CORE CHROMIUM COMPILER_PYTHON` checks the three pages for labels, headings, table headers, contrast, keyboard focus and reflow at 320 px. These are own rules, not a full WCAG audit. [Receipt](../../evidence/k6-studio-a11y-20261223T145004Z-52a2efdc/receipt.json)

`node tests/record_studio_scenario_d.cjs PYTHON PLAYWRIGHT_CORE CHROMIUM` records the Scenario D walkthrough with a timed transcript. [Recording](../../evidence/k6-studio-recording-20261222T065504Z-bf7b9d0e/scenario-d.webp)
