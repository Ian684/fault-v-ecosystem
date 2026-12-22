# ADR 0052: registration of LAB04, three external cores against the 2.0 SoC on 30 ECG patients

Date: 2026-12-23. Status: in force only while `evidence/owner-approval-*-lab04-registration/` holds the owner's approval of `contracts/lab04_registration.json` as it is now. Without that approval this is a draft, and `tests/run_lab04_registered.py` does not open the test data.

## 給 owner 的中文摘要

- 要回答的問題：同一個心電圖模型、同樣的輸入，三個標準 RISC-V 核心（B3、B4、B5）每一步要幾個時脈週期，跟 2.0 的 B10 相比差多少？
- 用 30 位病患的測試資料，就是 G10b 用過的那 30 位。B10 的紀錄已經有了，不重跑。
- 會跑 360 個 RTL 模擬（4 個格子 × 3 個核心 × 30 位病患），約 1.5 小時，不需要板子。
- 結果好壞都照實報告。先導測試已經顯示，`ecg5_gap` hop 32 這一格 B5 和 B10 差不多快，預期會是「不主張差異」。
- 要你決定的三件事在最後一節，每一件都附上建議。

## Question

How many clock cycles do three standard RISC-V cores need for one hop of the same exact streaming model, compared with the 2.0 SoC?

ADR 0038 asks for at least 30 independent units for a comparison that is not "limited". The ECG domain of hardware ADR-0037 has them. ADR-0037 section 4 already planned B0 to B5 on these cells, before any timing run, but nobody ran them (`v2/docs/reviews/G10B_AUDIT.md` lists this as a gap).

## Known before this registration

This is not a blind test. The B10 records were audited on 2026-12-21. The pilot (ADR 0048) ran B3, B4 and B5 on the tune fold on 2026-12-22, so the direction and the rough size are known: B5 needs about 6.4 times the cycles of B10 on `ecg5_flat` at hop 32 and about the same number on `ecg5_gap` at hop 32. New are 30 independent patients, exactness on the test fold and confidence intervals. Nobody has run B3, B4 or B5 on the test fold.

## What is fixed

`contracts/lab04_registration.json` holds the exact values. The runner refuses other files, models, cores or tool versions.

| Item | Value |
|---|---|
| Baselines | B3: the 1.0 core with the standard hardware multiplier (Zmmul). B4: PicoRV32, RV32IM. B5: CV32E40P, RV32IM with its Xpulp SIMD instructions |
| Candidate | B10, the frozen G10b records |
| Cells (hops) | `ecg5_flat` hop 32 (71) and hop 64 (45), `ecg5_gap` hop 32 (156) and hop 64 (78) |
| Primary comparison | B5 against B10 on `ecg5_flat` hop 32: the strongest external core on the cell that ADR-0037 section 3 made primary |
| Units | the 30 patients of G10b, in registered order |
| Input | the first hops of the same quantized record that B10 had, checked by hash |
| Measured time | from the F3 mark, written when the samples of the hop are in memory, to the write of the class. This is the L2 boundary of B10 |
| Firmware | the frozen G10 firmware (`e2cd0de`), the same streaming algorithm on all cores, GCC 13.2.0 `-O2` |
| Statistics | ADR-0024 section 6: drop 3 hops, median per patient, ratio baseline / B10 per patient, median of the ratios, 95 % interval from 2,000 paired draws with seed 20261203 |

The number of hops is what fits into 16 KiB of data memory together with the weights. B10 uses the same hop numbers, because its cost depends on them.

## Procedure

1. The runner checks the approval and all hashes.
2. It builds the simulators and images. The registered number of hops must be the largest one that fits.
3. Gate: on the tune fold, all 12 traces must be identical to the pilot's, cycle by cycle.
4. Only then it reads the test fold and runs the 360 simulations. Each may take 900 seconds.
5. Our own integer reference computes every class and logit. The classes must also equal those of the frozen B10 records, which come from the hardware's own reference.
6. The archive keeps all traces, so that anyone can repeat step 5 and the statistics.

## Rules

- **Failures stay in.** A patient with an error, a timeout or one wrong word stays in the denominator, and the cell is INCOMPLETE. Nothing is repeated to get a better result. Only simulations that never finished because the computer or the runner stopped are run again.
- **Claim.** "B10 needs fewer cycles" needs a median ratio of at least 1.05 and an interval above 1. "The external core needs fewer cycles" needs a ratio of at most 1/1.05 and an interval below 1. Everything else is NO_CLAIM.
- **Report.** All 12 comparisons are reported, whatever they show.
- **LAB04** can become PASS when all 12 comparisons are complete and exact, the synthesis run in the contract verifies, and the independent audit agrees. The direction of the result does not matter.
- **Changes.** A changed cell, unit, rule or locked file needs a new registration and a new approval. This one is then kept.

## What the result will not show

- **Time or energy.** The unit is cycles. B3, B4 and B5 have synthesis estimates only (`lab04-synth-20261222T084021Z-d3a1bc31`), and B5 misses 50 MHz in that estimate.
- **The best possible software.** The firmware uses Xpulp dot products on B5 and plain C on B3 and B4. A library tuned for one core could be faster.
- **Equal memory systems.** B4 and B5 run with an ideal memory that answers after one cycle. This favours them.
- **A board measurement.**

## For the owner to decide

| Question | Proposal |
|---|---|
| Who runs, who audits? | This side runs, because the runner and the pilot exist here. The hardware session audits the archived traces with its own reference and its own statistics. Neither side checks itself |
| What about B0, B1 and B2 on ECG? | NOT_RUN, with this reason: LAB04 does not need them, no G10b rule uses them, and G10 reports them against B10 on two other domains. The hardware session records it as a deviation from ADR-0037 section 4 |
| Is a board run part of it? | No. The LAB04 row asks for RTL and FPGA synthesis. The board stays NOT_RUN for B3, B4 and B5, which have no bitstream |

An approval of the contract accepts the three proposals.
