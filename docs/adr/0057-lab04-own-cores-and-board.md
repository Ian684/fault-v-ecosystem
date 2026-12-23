# ADR 0057: B0, B1 and B2 on the LAB04 cells, and all six baselines on the PYNQ-Z2

Date: 2026-12-23. Status: in force as `contracts/lab04_extension.json` fixes it. Both were committed before the first run of B0, B1 or B2 on the test patients and before any board run.

This gives no gate credit. LAB04 rests only on the contract that the owner approved (ADR 0052, sha256 `e88da2bb…`), and that contract does not change.

## 給 owner 的中文摘要

- LAB04 本身只需要 B3、B4、B5。你說「都做，但希望今天可以跑完」，所以這裡再加兩件事。
- 第一件：同樣的 4 個格子、同樣的 30 位病患，也跑 1.0 晶片的三種用法（B0、B1、B2），一樣和 2.0 的 B10 比。
- 第二件：B0 到 B5 共 720 次執行，全部在你的 PYNQ-Z2 上再跑一次。規則只有一條：板子寫出的每一個數值和它的時脈週期，都要和模擬相同。
- 結果好壞都照實報告。這份文件在開跑前先存好，之後改規則就要另寫一份。

## Why

ADR 0052 proposed not to run B0, B1 and B2 and to leave the board out, because LAB04 needs neither. The owner approved that contract and, in the same message, ordered both: 「都做，但希望今天可以跑完」. This document replaces those two proposals. The owner has not read this text; it only writes down how the ordered work is done.

It also closes a gap of hardware ADR-0037 section 4, which planned B0 to B5 on these cells.

## Known before this was committed

This is not a blind test either.

- The B10 records, audited on 2026-12-21, and the pilot of B3, B4 and B5 on the tune fold (ADR 0048).
- A pilot of B0, B1 and B2 on noise and the tune fold (`lab04-own-pilot-20261223T052414Z-bbaf8300`). There B0 needs about 1,450 times the cycles of B10 on `ecg5_flat` at hop 32, B1 about 33 times and B2 about 18 times. On `ecg5_gap` at hop 32 it is about 93, 5.2 and 4.9 times. So all 12 comparisons are expected to go to B10.
- The registered run of B3, B4 and B5 was under way. About 90 of its 360 simulations had finished, all B3. Nobody had read a result. Only the number of finished files was counted, and that none had ended with an error.

New are 30 independent patients, exactness on the test fold, confidence intervals and the board.

## B0, B1 and B2

| Item | Value |
|---|---|
| Cores | all three on the unmodified 1.0 SoC. B0: plain RV32I. B1: with the custom instructions. B2: also with the DOT4 engine |
| Firmware | the frozen G10 firmware (`e2cd0de`) with the flags of hardware ADR-0027, the same source as B3 to B5 |
| B2 thresholds | the rule of hardware ADR-0028 section 2.5: the fastest of eight candidates on the tune fold, the earlier one on a tie. Result: `0,1,1` in all four cells |
| Cells, hops, patients, samples, B10 records, statistics | those of ADR 0052, unchanged |
| Primary comparison | B2 against B10 on `ecg5_flat` hop 32: the strongest use of the 1.0 chip on the primary cell of LAB04 |
| Claims and failures | the rules of ADR 0052, unchanged: all 12 comparisons are reported, a failed patient stays in the denominator |

The registered number of hops also fits into memory for B0, B1 and B2. On `ecg5_flat` it is the largest that does.

**The simulator.** The testbench of the 1.0 chip needs more than half an hour for one B0 run, so more than two days of computing for all 120. So these runs use the LAB04 shell (`tests/lab04_board/shell.sv`): the same RTL with the FPGA model of the SRAM and a recorder that stores every status write with its clock cycle. Two checks tie it to the old testbenches:

- On the tune fold, B1, B2 and a short B0 run give the same words in the same cycles as the testbench of the chip (`lab04-own-pilot-20261223T052414Z-bbaf8300`).
- All 360 registered runs of B3, B4 and B5 are repeated in the shell. Each must give the words and cycles of the registered LAB04 run. If one differs, nothing here is complete.

## The board

The shell is the same source on the board. It has one core, its memories and the recorder behind an AXI register window, one bitstream for each core: 1.0 SoC, 1.0 SoC with Zmmul (B3), PicoRV32 (B4) and CV32E40P (B5). `tests/lab04_board/host.py` loads the programs and reads the recorder, and it also drives the simulated shell.

- **What runs:** the 720 images of the simulations, checked by hash on the board before each run.
- **Pass rule:** every run ends, and every status write has the word and the cycle of the simulated run. The lowest stack address, the halt cause and the number of bad accesses must be equal too. A single difference means that the board run is not complete.
- **Results:** exactness and the comparisons with B10 are computed again from the board's own records.
- **Failures:** a run is repeated only when the transfer, the power or the computer failed. The failed record is kept.
- **Clock:** 50 MHz, and 40 MHz for CV32E40P. If a build misses its timing, it is built again for a lower clock. The unit is cycles, which do not depend on the clock.
- **Session:** a few typed commands in the owner's root terminal in Jupyter. The file server of ADR 0044 brings the bundle to the board and the records back, both checked by hash. Its remote agent and its key are not used. The owner approved the session: 「你要上板就直接上，我核准，已經登入硬體端已經在用了」. It starts when the hardware session has left the board.

## What it will not show

- **Time or energy.** FPGA clocks of baselines say nothing about a chip.
- **A new B10 measurement.** B10 is not run again. On this board it was measured on 2026-12-21 for `ecg5_flat` hop 32, with the cycles of the frozen records (`k8-g10b-board-audit-20261221T130748Z-0c4e47f1`). The other three cells have B10 records from simulation only.
- **Real memory delays.** Block RAM answers after one cycle, like the memories in the simulation. A chip with slower memory would make B4 and B5 slower.
- **An outside judgement.** This side writes, runs and checks this. As for LAB04, the hardware session then checks the archived traces with a program of its own (`v2/benchmarks/lab04_audit/extension.py` in its repository). Both sides work for the same owner.
