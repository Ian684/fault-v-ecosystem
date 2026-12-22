# LAB04: input for the registration

2026-12-22, from the ecosystem session. This was the input. The registration itself is now drafted in [ADR 0052](../adr/0052-lab04-registration.md) and waits for the owner. Nothing here is registered and nothing here changes a status. LAB04 stays PARTIAL.

## Why it can be done now

- ADR 0038: a comparison that is not "limited" needs at least 30 independent paired units in one cell. G10 has 6 bearings (pu3) or 9 recordings (fault9), and the 30 speech speakers do not fit B3, B4 or B5.
- The ECG domain has 30 patients. Hardware ADR-0037 §4 was registered on 2026-12-20, before any timing run. It already says that B0–B5 run on the ECG cells if the model fits. The frozen registry lists only B6, B7 and B10, and `v2/docs/reviews/G10B_AUDIT.md` records the missing B0–B5 dispositions as a registration gap. This closes that gap. It is not a comparison picked after the results.

## What the pilot measured

`evidence/lab04-ecg-pilot-20261222T081335Z-b7487064` ([ADR 0048](../adr/0048-lab04-ecg-pilot.md)): RTL simulation, seeded noise and the tune fold only. Fold 10 was not opened. All 2,688 hops were exact (class and all logits against our own integer reference). No gate credit.

"Hops" is what fits in the 16 KiB data memory together with the weights. It is the same on all three cores, and one more hop does not link. B3 to B5 are medians of the warm hops on the tune stream. B10 is the median over the 30 frozen G10b units, using the same hop indices. The two sides use different records, so this is a planning table and not a paired result.

| Cell | Hops (warm) | B3 | B4 | B5 | B10 | B5 / B10 |
|---|---|---|---|---|---|---|
| ecg5_flat, hop 32 | 71 (68) | 671,932 | 481,322 | 34,947 | 5,495 | 6.36 |
| ecg5_flat, hop 64 | 45 (42) | 871,250 | 604,496 | 45,818 | 6,434 | 7.12 |
| ecg5_flat, hop 128 | 26 (23) | 1,219,921 | 843,044 | 67,596 | 8,348 | 8.10 |
| ecg5_flat, hop 256 | 14 (11) | 1,915,919 | 1,320,189 | 111,151 | 12,186 | 9.12 |
| ecg5_gap, hop 32 | 156 (153) | 259,126 | 172,510 | 23,153 | 23,130 | 1.00 |
| ecg5_gap, hop 64 | 78 (75) | 445,862 | 294,088 | 34,138 | 26,332 | 1.30 |
| ecg5_gap, hop 128 | 39 (36) | 816,172 | 536,026 | 56,080 | 32,802 | 1.71 |
| ecg5_gap, hop 256 | 19 (16) | 1,557,644 | 1,019,910 | 99,970 | 45,632 | 2.19 |

## What the registration has to say openly

1. The direction and the rough size are known before the registration. It adds 30 independent patients, exactness on the test fold and confidence intervals. It is not a blind test.
2. **On ecg5_gap at hop 32, CV32E40P with Xpulp is as fast as B10.** The expected verdict is NO_CLAIM. The cell has to be registered and reported anyway.
3. The unit is cycles. Time at each core's own clock needs placed and routed designs, which do not exist for B3, B4 and B5. In synthesis, B5 misses 50 MHz (see below).
4. B5 runs with its SIMD extension (`-DB5_XPULP`, `COREV_PULP=1`), its strongest setting. B3 and B4 run plain C with a hardware multiplier.

## Proposed registration

| Item | Proposal | Reason |
|---|---|---|
| Cores | B3 `v1_zmmul_p` at `e2cd0de`, B4 PicoRV32 `ef203c2b`, B5 CV32E40P `360d2728`; flags of `tests/lab04.sh` | same pins as G10 and ADR 0038 |
| Candidate | B10, the frozen G10b records (30 units, `stream_sha256` per record) | already run and audited; no rerun needed |
| Primary cell | ecg5_flat, hop 32 | fixed by ADR-0037 §3 before any timing |
| Secondary cells | ecg5_gap at hop 32, both models at hop 64; all reported | they also have at least 40 warm hops |
| Hop 128 and 256 | descriptive, or left out | fewer than 40 warm hops |
| Units | the 30 registered G10b patients in registered order | the bootstrap depends on the order |
| Hops | the counts in the table, fixed beforehand; both sides use indices 3 to N−1 | B10's cost moves with the index: 5,495 cycles over the first 71 hops, 5,675 over all 156 |
| Boundary | F3 write to class write, as in ADR 0038 | the same boundary as B10's L2 |
| Statistics | ADR-0024 §6: median per unit, ratio per pair, 2,000 paired draws, seed 20261203, 5% minimum | unchanged |
| Exactness gate | the tune stream before fold 10 is opened; then every class and logit | as in ADR-0037 |
| Failures | stay in the denominator; one missing unit makes the cell INCOMPLETE | as in ADR 0038 |

The audit is ready: `tests/lab04_registered.py` refuses to run without the owner's approval of the contract, and applies the hop rule to both sides.

## Synthesis

`evidence/lab04-synth-20261222T084021Z-d3a1bc31` (`tests/run_lab04_synth.py`), Vivado 2022.2, xc7z020clg400-1, 20 ns clock, core only, out of context:

| Core | LUT | FF | DSP | Setup slack | Estimated period |
|---|---|---|---|---|---|
| B3 `fault_v_cpu` | 2,684 | 1,761 | 10 | +8.52 ns | 11.5 ns |
| B4 PicoRV32 | 1,483 | 844 | 4 | +13.49 ns | 6.5 ns |
| B5 CV32E40P with Xpulp | 6,877 | 2,488 | 7 | **−1.55 ns** | 21.5 ns |

- The older synthesis (`k5-external-synth-*`) did not match the simulation. PicoRV32 had the slow multiplier and no barrel shifter. CV32E40P had Xpulp off (4,543 LUT). The B3 core `v1_zmmul_p` had never been synthesized. The new script reads the parameters from the simulated testbenches, so the two cannot differ.
- B5 misses 50 MHz in this estimate. Its cycle counts must not be turned into time at 50 MHz without a placed and routed design that meets the clock.
- These are synthesis estimates. They are not achieved clocks.

## Cost

At the pilot's speed the four cells take 9.0 hours of B3 simulation on one process, 0.4 for B4 and 0.1 for B5. B3 ran 2.2 times faster with `-O3 --x-assign fast --x-initial fast -CFLAGS -O3` and gave the identical log (one cell, `ecg5_gap` at hop 256). With that and four processes it is a little over one hour. No synthesis or board time is needed.

## Open points

- **Hardware:** Who runs it? Our runner exists, so the hardware session could run it with its own harness and we audit, or the other way round. One side should not do both.
- **Hardware:** B0, B1 and B2 also need a disposition for ADR-0037 §4. LAB04 does not need them.
- **Owner:** The LAB04 row asks for "RTL + FPGA synth". ADR 0038 also mentions a board pairing, which the row does not. We propose to register simulation and synthesis, and to state the board as NOT_RUN. A board pairing would need bitstreams for B3, B4 and B5.
