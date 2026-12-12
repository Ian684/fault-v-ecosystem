# ADR-0024: G10 frozen-benchmark registration (before any G10 measurement)

- **Date:** 2026-12-09
- **Status:** REGISTERED (stage 1 of 2). Written before any G10 timing run. Decided under the standing instruction to follow my recommendations.
- **Spec:** `Fault-V_2.0_Diamond_Claude_Development_Spec.md` v1.0, sha256 `8ddd45f4…a5` (§7.1 baselines, §7.3 boundaries and statistics, §9 Phase 10, §11 thresholds). The spec is not in the repo (v2/CLAUDE.md).
- **Machine-readable copy:** `benchmarks/g10/registry.json`. Analysis script: `benchmarks/g10/analyze.py` (sha256 recorded in the registry).
- **Reviewer:** pending.

## 1. Two-stage freeze

The spec asks for the frozen config and run order to be committed before the test (Phase 10.1). B6, B7, B8 and B9 do not yet exist as firmware on the 2.0 SoC, so the freeze is in two stages:

1. **Stage 1 (this ADR):** baseline definitions, workloads, boundaries, metrics, statistics, run order rule, decision rules and the analysis script. Nothing here may change after this commit without a new ADR that keeps this one.
2. **Stage 2 (`registry.json` → `frozen: true`):** the source/RTL/firmware/tool hashes of every configuration, recorded after each one passes its exactness gate (§4) on **tune** streams only. The test-split timing runs start only after the stage-2 commit.

Development, debugging and tuning of every configuration use the speech **tune** split and the Paderborn/CWRU tune data only. The test split is opened only by the frozen run.

## 2. Configurations (spec §7.1 mapped to Alt-1)

The research question is Alt-1's (ADR-0008): does the **hardware** exact-streaming state engine beat the strongest exact streaming that firmware can do on the **same** engine, SRAM and clock? So B7 is software-managed reuse on the 2.0 engine, and B10 is hardware-managed reuse. B10 ≠ B7 is the H-J2 / R03 comparison.

| ID | Platform | Definition | Status before G10 |
|---|---|---|---|
| B0 | 1.0 SoC | 1.0 RV32I firmware | timed out at G1 (kept as a failed run); re-run with the G1 limit and report TIMEOUT if it recurs |
| B1 | 1.0 SoC | 1.0 custom ISA firmware (B7-SW on 1.0) | measured at G1 (fault9 / CWRU); re-run on the frozen speech workload |
| B2 | 1.0 SoC | 1.0 DMA + DOT4 best mode | **not measured yet**; build and run |
| B3 | 1.0 SoC + Zmmul | plain optimized C, hardware multiply | measured at G3; re-run on the frozen workload |
| B4 | PicoRV32 (fixed commit, G1) | same C as B3, same memory sizes | measured at G1; re-run, plus synthesis |
| B5 | CV32E40P or a comparable second mature core | E11 | not started; BLOCKED is recorded if it cannot be integrated, and a substitute needs the human's approval (spec §7.1) |
| B6 | 2.0 SoC | full-window dense exact: each hop EPOCH, then the whole window is fed and every layer recomputed through the same sequencer and engine | firmware variant `-DB6_DENSE` to build |
| B7 | 2.0 SoC | **software-managed exact reuse on the same engine**: firmware keeps mirrored (double-written) rings so each new frame's receptive field is contiguous, and issues one `DENSE_BUF` job per new frame per layer (config words rewritten while the sequencer is idle); same SRAM budget; optimized with the same effort as B10 (descriptor precompute, no per-hop recomputation of addresses, overlap of CPU work with engine jobs where the bus allows) | firmware variant `-DB7_SWSTATE` to build; design notes go into ADR-0025 before stage 2 |
| B8 | 2.0 SoC, `CERT_EN=1` (C08 class scheme) | B6 + certified head, class-only output, fixed policy | firmware variant to build on the G6 hardware |
| B9 | 2.0 SoC, `CERT_EN=1` | B10 + certified head, class-only, fixed policy `CERT_ALWAYS` | firmware variant to build |
| B10 | 2.0 SoC, `CERT_EN=0` | full deployable policy: hardware state engine, policy `ALWAYS_FULL` (ADR-0021), `FAST_GAP` firmware; the G8 K4 RTL (`CPU_REQ_REG=1`, `CPU_REQ_DEC=1`) | built (G7/G8) |
| B11 | — | H-P rejected at G0 (`REJECTED_OPTIONAL`, R07); not run | — |

Every 2.0 configuration uses the same RTL commit, the same core (`v1_zmmul_p`), the same SRAM macro model, the same compiler flags (`-O2 -march=rv32i_zmmul`), the same model images from `tools/fv2c.py` and the same clock. Only the firmware variant and, for B8/B9, `CERT_EN` differ. A configuration that needs more SRAM than the budget is rejected, not enlarged.

## 3. Workloads

- **Primary:** Speech Commands v0.02 kws10, `kws10_primary_flat` (`freeze_g1.json`), hop 256 (32 ms).
- **Hop sweep:** 256, 512, 1024, 2048 on both speech models.
- **Model instances:** kws10 flat (primary), kws10 GAP, Paderborn pu3 flat and GAP (`freeze_g1_pu.json`, hops 32, 64, 128, 256 at 16 kHz), and CWRU fault9 GAP/flat (pilot domain, reported as a third domain, not as a claim).
- **Kernels (spec §7.1):** DOT length sweep (16…1024), MAC + requant, memcpy / stride / bank-conflict patterns, Conv1D / Dense / pooling, on B2, B6/B10 engine paths and B3/B4 software.
- **CoreMark / Embench:** ported to B3/B4 only if the port builds in the 16 KiB IMEM; never called an official score.

## 4. Exactness gate (hard limit, spec §8)

Before stage 2, every configuration must reproduce the oracle (`reference/oracle.py`, full recomputation) on every hop of a tune stream of at least 200 hops per model and hop size, including an EPOCH mid-stream and a reset. Any mismatch is `REJECT_CORRECTNESS` for that configuration: the minimal counterexample is kept, the fix gets a full regression, and the configuration is still reported. B8/B9 certified classes must equal the full INT8 class (0 mismatches) and their certificates must pass `reference/cert_checker.py`.

## 5. Boundaries and metrics (spec §7.3)

Measured in the SoC testbench (SIM, cycle-accurate RTL) with cycle stamps written by the firmware to the stream output port (stamp words are recorded but carry no data):

- **L0** engine busy cycles (`seq_busy`) per hop.
- **L1** cycles of each kernel/entry job.
- **L2** (primary): from the first command after the hop's samples are in the ring to the class word written. Includes commands, data preparation and moves, bounds and fallback.
- **L3:** hop-to-hop interval with the sensor FIFO kept full (input copy included).
- **L4:** cold boot to the first class (model image load excluded in SIM, reported separately on the board).
- Also: MACs executed (engine counter), bytes read/written per region, peak SRAM (compiler plan + stack high-water mark measured by stack painting), certificate rate, fallback rate and fallback tail (B8/B9).
- Cycles are the primary unit. Time = cycles / clock, reported per configuration at (a) one common clock and (b) each configuration's own achieved clock (G8 routed numbers for the 2.0 SoC, G1/G3 numbers for the 1.0 SoC, PicoRV32 at its own Fmax). These two are never mixed in one ratio.
- Accuracy (E48) is the G1 test evaluation (ADR-0014), reported as a model property, separate from hardware claims; G10 additionally reports class consistency (each configuration's class = oracle class) on the frozen test streams.

## 6. Statistics (spec §7.3)

- **Independent unit:** a test speaker (speech) or a test bearing (Paderborn). Consecutive hops share history and are not independent.
- **Streams:** the first 30 test speakers in `data.streams("test")` order (file order, not chosen by result); each stream is all clips of one speaker concatenated, at least 40 hops at hop 256. Paderborn: all 6 test bearings (fewer than 30, so its results are marked `limited`; no gate credit from them).
- **Warm-up:** the first 3 hops of each stream after EPOCH are warm-up (reported separately as cold), the rest are warm.
- **Per-unit statistic:** median warm L2 cycles of the stream.
- **Paired comparison:** for each pair (baseline, candidate) and each speaker, ratio `T_baseline / T_candidate` of the per-unit medians; summary = median over speakers, with IQR and p95 of per-hop values; 95% CI by paired bootstrap over speakers, 2,000 draws, seed 20261203.
- **Run order:** all (configuration × stream) runs are executed in an order drawn by `analyze.py order` with seed 20261209 and stored in `benchmarks/g10/run_order.json` at stage 2. SIM is deterministic, so order only matters for reproducibility; it is fixed anyway. Board runs use the same rotated order.
- **Failures:** a timeout or error stays in the denominator as a failure; nothing is dropped.
- **Aggregation over models/hops:** geometric mean of per-cell medians, equal weight per cell; every cell is also reported.
- **"Improvement" requires** a CI that excludes 1 and a median difference ≥ 5% (spec §8); otherwise "no claimed difference".

## 7. Decision rules (pre-registered)

| Row | Supported if | Otherwise |
|---|---|---|
| R01 / H-R | B6/B10 L2 ≥ 2.0 on the primary cell, CI excluding 1, B10 exact | not supported |
| R02 / H-C | B9 vs B10: class mismatches 0 and net L2 gain > 0 including bound work and fallback, CI excluding 1 | not supported (already NOT_SUPPORTED at G0/G6; measured here for the record) |
| R03 / H-J2 | B7/B10 L2 ≥ 1.20 on the primary cell, CI excluding 1 | not supported; if the CI straddles 1.20, indeterminate |
| R04 / H-A | legally fed engine utilization ≥ 80% on the B10 primary workload (L0 MACs / (4 × L0 cycles)), and a Pareto gain at equal resources vs A0 (B2) | not supported |
| R05 | B6/B10 ≥ 2× and MAC reduction ≥ 40% on the primary model; secondary domain fully reported | not supported |

Spec §11 stretch targets (B6 ≥ 3×, B7 ≥ 1.5×) are reported against the same numbers.

## 8. Board (BOARD_MEASURED)

The spec prefers same-board measurement for the main benchmark. B7 and B10 (and B6 if the bitstream budget allows) are built at 50 MHz with the G8 board boundary and run on the PYNQ-Z2 with the same streams and order. This needs the human's board session (sudo key). If the board is not available, the SIM result is the evidence and the board row is recorded as NOT_RUN, not as passed.

## 9. What would change this registration

Only a new ADR, with this one kept, for: a configuration that cannot be built as defined (then its row is BLOCKED or redefined with the reason before any test run), or a tool failure. Results never change it.
