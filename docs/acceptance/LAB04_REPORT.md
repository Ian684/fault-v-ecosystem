# LAB04: six baselines against the 2.0 SoC on 30 ECG patients

Date: 2026-12-23. Rules: [ADR 0052](../adr/0052-lab04-registration.md) for B3, B4 and B5, approved by the owner before the test data were opened. [ADR 0057](../adr/0057-lab04-own-cores-and-board.md) for B0, B1, B2 and the board; it gives no gate credit.

## 中文摘要

- 同一個心電圖模型、同樣 30 位病患的輸入，比較每推進一步要幾個時脈週期。2.0 的 B10 在 24 組比較中有 23 組比較少。
- 剩下的一組不主張誰快：`ecg5_gap` 每步 32 個取樣時，B5（CV32E40P 加 Xpulp）和 B10 一樣快。
- 主要比較：B5 需要 B10 的 6.36 倍週期。1.0 晶片用 DOT4 引擎（B2）需要 18.3 倍。
- 六種基準的 720 次執行也在 PYNQ-Z2 上跑過，每個數值和它的時脈週期都和模擬相同。
- 單位是時脈週期，不是時間或耗電。

## Clock cycles for one hop

Median over 30 patients of the median per patient, after three warm-up hops.

| Baseline | `ecg5_flat` hop 32 | `ecg5_flat` hop 64 | `ecg5_gap` hop 32 | `ecg5_gap` hop 64 |
|---|---:|---:|---:|---:|
| B0, 1.0 chip, plain RV32I | 8,274,890 | 10,576,832 | 2,477,540 | 4,565,583 |
| B1, 1.0 chip, custom instructions | 178,620 | 228,945 | 119,322 | 170,272 |
| B2, 1.0 chip, DOT4 engine | 100,702 | 145,460 | 113,410 | 160,644 |
| B3, 1.0 core with Zmmul | 672,175 | 871,136 | 259,147 | 445,928 |
| B4, PicoRV32 | 481,418 | 604,525 | 172,524 | 294,102 |
| B5, CV32E40P with Xpulp | 34,970 | 45,830 | 23,161 | 34,140 |
| B10, 2.0 | 5,495 | 6,434 | 23,130 | 26,332 |

## Ratio to B10

Median of the 30 ratios, with the 95 % interval. Above 1 means that B10 needs fewer cycles. A claim needs at least 1.05 and an interval above 1.

| Baseline | `ecg5_flat` hop 32 | `ecg5_flat` hop 64 | `ecg5_gap` hop 32 | `ecg5_gap` hop 64 |
|---|---:|---:|---:|---:|
| B0 / B10 | 1,505 [1,487, 1,524] | 1,644 [1,619, 1,657] | 107.1 [105.4, 109.7] | 173.4 [172.2, 176.8] |
| B1 / B10 | 32.51 [32.51, 32.51] | 35.58 [35.58, 35.58] | 5.16 [5.16, 5.16] | 6.47 [6.47, 6.47] |
| B2 / B10 | 18.33 [18.32, 18.33] | 22.61 [22.61, 22.61] | 4.90 [4.90, 4.90] | 6.10 [6.10, 6.10] |
| B3 / B10 | 122.3 [122.3, 122.3] | 135.4 [135.4, 135.4] | 11.20 [11.20, 11.20] | 16.93 [16.93, 16.93] |
| B4 / B10 | 87.61 [87.61, 87.61] | 93.96 [93.96, 93.96] | 7.46 [7.46, 7.46] | 11.17 [11.17, 11.17] |
| B5 / B10 | 6.36 [6.36, 6.36] | 7.12 [7.12, 7.12] | 1.001 [1.001, 1.001] (no claim) | 1.297 [1.296, 1.297] |

The primary comparison of LAB04 is B5 on `ecg5_flat` hop 32. The primary one of the extension is B2 on the same cell.

## Exactness

| Run | What ran | Result |
|---|---|---|
| [`lab04-registered-20261223T052023Z-6eee3e7a`](../../evidence/lab04-registered-20261223T052023Z-6eee3e7a/receipt.json) | B3, B4, B5 in simulation | 360 runs, 31,500 hops, every class and logit equal to our integer reference |
| [`lab04-own-run-20261223T054522Z-846c5892`](../../evidence/lab04-own-run-20261223T054522Z-846c5892/receipt.json) | B0, B1, B2 in simulation, and B3 to B5 again in the board's shell | 360 runs, 31,500 hops exact; the 360 repeated runs have the words and cycles of the registered run |
| [`lab04-board-20261223T084854Z-57f608fc`](../../evidence/lab04-board-20261223T084854Z-57f608fc/receipt.json) | B0 to B5 on the PYNQ-Z2 | 720 runs, 567,720 status writes: the word and the cycle of each equal the simulation; 63,000 hops exact |

## Independent audit

The hardware session, a different Claude session and also an AI tool, audited the archived traces with its own program: its own integer model as the reference, its own copy of the B10 records and its own statistics. It imports none of our code. It agrees in 12 of 12 comparisons of LAB04 and 12 of 12 of the extension (hardware commit `2994b77`, ADR-0040 there). It also compared the board records with the simulation: 720 of 720 runs and all 567,720 status writes are equal (`9be030d`).

We ran its committed programs again on the committed records. The result files are the same byte for byte: [simulation](../../evidence/lab04-independent-audit-20261223T083209Z-dce02707/receipt.json), [board](../../evidence/lab04-independent-audit-20261223T085243Z-373c960d/receipt.json). No person outside the project has reviewed the comparison.

## The bitstreams

| Shell | Baselines | Clock | Setup slack | LUT of the core | DSP of the core |
|---|---|---:|---:|---:|---:|
| `soc10` | B0, B1, B2 | 50 MHz | 0.451 ns | 5,252 | 9 |
| `zmmul` | B3 | 50 MHz | 0.083 ns | 5,447 | 13 |
| `pico` | B4 | 50 MHz | 2.557 ns | 1,913 | 4 |
| `cv32` | B5 | 40 MHz | 0.224 ns | 7,020 | 7 |

All four are placed, routed and timed with Vivado 2022.2 ([`lab04-bitstreams-20261223T052024Z-67b5bf74`](../../evidence/lab04-bitstreams-20261223T052024Z-67b5bf74/receipt.json)). The earlier synthesis estimate for the bare cores is `lab04-synth-20261222T084021Z-d3a1bc31`.

## What it does not show

- **Time or energy.** The unit is cycles. On this FPGA the CV32E40P shell runs at 40 MHz and the others at 50 MHz, which says nothing about a chip.
- **The best possible software.** The firmware uses dot products on B2 and B5 and plain C on B0, B3 and B4. A library tuned for one core could be faster.
- **Equal memory systems.** B4 and B5 have a memory that answers after one cycle. This favours them.
- **A blind test.** The direction and the rough size were known from the pilots.
- **B10 on the board in all cells.** It was measured there for `ecg5_flat` hop 32 only (`k8-g10b-board-audit-20261221T130748Z-0c4e47f1`). The other B10 records come from simulation.
