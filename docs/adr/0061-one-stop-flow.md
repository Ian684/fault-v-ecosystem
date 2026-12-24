# ADR 0061: from a trained network to the board on one page, and a demo without installation

Date: 2026-12-23. Status: accepted.

## 給 owner 的中文摘要

- FaultStudio 多一頁「放上你的模型」：交出 ONNX 和範例資料，約 5 秒後看到四個答案（放不放得下、來不來得及、答案差多少、晶片是否照做），接著播放訊號，再按一次送上 PYNQ-Z2。
- 同一頁可以做成不必安裝的網站：軸承異常警報直接在瀏覽器裡執行晶片的指令，時間上限和證明也在瀏覽器裡算。訪客可以調整損傷和轉速。
- owner 同意後，網站在 2026-12-24 公開：<https://ian684.github.io/fault-v-ecosystem/>。

## Decision

1. `fv v2 check` puts the existing parts together: import, compile, time bound, proof and a replay of the example windows. The page `flow.html` shows its report and adds no result of its own.
2. The board run takes the files of that report, checks their hashes, and needs an open board session (ADR 0044). `tests/run_flow_board.py` compares every word with `fault-nn/stream_v2.py`, not with FaultSim.
3. `packages/fault-studio/build_site.py` writes the same page for a plain web server. Python runs in the browser with Pyodide 314.0.8 from the jsDelivr CDN. The page packs the unchanged modules of this repository and the image that ran on the board; it refuses to build if one of these files differs from the board receipt.
4. The online page runs the bearing alarm only. A visitor's own network needs the compiler with GCC, so it stays in the local version.
5. The site is public since 2026-12-24, with the owner's approval. The job `site` in `.github/workflows/test.yml` builds and publishes it with GitHub Pages after the tests of `main` pass.

## How it is checked

| Check | Result |
|---|---|
| PYNQ-Z2, bearing alarm, two boots of 60 answers | every word equal to the reference ([receipt](../../evidence/flow-board-20261223T144654Z-523e3cd7/receipt.json)) |
| The page with the local service and the board (`tests/run_studio_flow.cjs`) | [receipt](../../evidence/k6-studio-flow-20261223T145204Z-89eea707/receipt.json) |
| The online page in Chromium (`tests/run_studio_site.cjs`) | time bound and proof equal to the recorded run; 192 answers for four new signals equal to the reference ([receipt](../../evidence/k6-studio-site-20261223T150207Z-fa837258/receipt.json)) |
| The published site (`tests/run_studio_site.cjs … PUBLIC_URL`) | its files are those of the checkout, and the same checks pass ([receipt](../../evidence/k6-studio-site-20261224T005558Z-5bf55a12/receipt.json)) |
| The packed files without this repository and without onnx (`tests/test_studio_site.py`) | same answers as the reference |

## Limits

- The vibration is synthetic, on the page and in the training data. The network learned damage of 0.25 to 0.6 g and 24 to 31 turns per second. Outside this range, or with light damage, it misses faults, and the page says so.
- The online page downloads about 9 MB at the first visit and needs the CDN.
- The online page is a simulation in the browser. The board result that it cites is the recorded run.
