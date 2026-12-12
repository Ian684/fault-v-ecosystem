# ADR-0007: G0 verdict — NO_GO for the certified-head core (C2, H-C/H-J); direction needs human choice

- Date: 2026-12-03 · Status: ACCEPTED as research result; **next direction REQUIRES HUMAN APPROVAL** (spec §6, §8.1)
- Evidence: g0_pilot_20261203T074141Z_33948b0c (CWRU4), g0_harder_20261203T080801Z_5285416a (fault9 hop128),
  g0_harder_20261203T082536Z_2457358b (speech hop256), g0_harder_20261203T084025Z_efebe69b (fault9 hop64),
  g0_harder_20261203T084135Z_ec604b7f (speech hop128). All SIM + op-count estimates; oracle spot checks all exact; 0 certificate mismatches anywhere.

## Iterations used (spec allows two evidence-backed revisions before NO_GO)
1. Certificate form: frame-major (24 variants) -> hidden-major (net 0.6x -> 1.10x on CWRU4).
2. Certificate cost: naive -> incremental pairwise update; plus per-class-interval O(K) variant.
3. Data/model (direction (a), human-approved): harder data (CWRU fault9 cross-load), second domain (Speech Commands), GAP-head threat, most favourable small hops.

## Results that decide it (B9 = reuse + certified head, B7 = optimized exact reuse + full head, op weight 1)
| Task | hop | head share of B7 | deployable B9/B7 (best variant) | ideal (free bound) | GAP head |
|---|---|---|---|---|---|
| CWRU4 (trivial, 100% acc) | 128 / 64 | 45% / 62% | 1.10 / 1.15 (pairwise) | 1.19 / 1.29 | not tested |
| CWRU fault9 | 128 | 45% | 0.96-1.03 (class) | 1.11-1.17 | **acc 92.8% vs flat 90.0%, 1.73x cheaper than flat B7** |
| CWRU fault9 | 64 | 62% | 0.94-1.04 (class) | 1.16-1.25 | — |
| Speech kws10 | 256 | 37% | 0.92-0.96 (class) | 1.03-1.10 | FP32 44.5% vs flat 55.6% (flat better); INT8 PTQ broken for both (see below) |
| Speech kws10 | 128 | 54% | 0.88-0.95 (class) | 1.05-1.15 | — |

- R03 needs B9/B7 >= 1.20 with CI. No deployable variant on any non-trivial task exceeds 1.04; even a zero-cost bound exceeds 1.20 only for one fault9 seed at hop 64, where a GAP head is already more accurate and cheaper.
- Pairwise certificates scale with K^2 (72 pairs at K=9) and lose; per-class intervals are cheaper but certify later.
- Where the premise holds (speech: position-sensitive head clearly better in FP32), the certificate still has no net benefit.

## Verdict
- H-C: exactness SUPPORTED (0 unsound accepts; proofs + reduced exhaustive), net benefit NOT SUPPORTED.
- H-J: NOT SUPPORTED (cannot reach 1.20x; mostly < 1.0x deployable).
- H-P: NOT SUPPORTED on the Fault-V datapath (INT4 head cost 1.42x).
- H-R: SUPPORTED in pilot (B6/B7 4.96x at hop 128, 6.86x at hop 64, bit-exact) but it is prior art in software (StreamiNNC, TinyDéjàVu).
- H-A: NOT TESTED.
=> G0 = **NO_GO for the spec's core claim (C2/H-J)**. Not NO_GO_NOVELTY: the failure is on benefit, before novelty was settled.

## Side finding (G1 item, not a direction change)
Speech INT8 PTQ loses 14-18 pp vs FP32 on identical per-clip inputs (input uses ~4.5 LSB on average); QAT or a better
input scaling is required before any speech accuracy claim. The CWRU INT8 loss is small (fault9 flat 0.899 INT8 vs 0.927 FP32 mean).

## Alternatives for the human to choose (no silent topic change)
- **Alt-1 (recommended): Exact streaming SoC with memory-feed co-design.** Keep C1 but as hardware: a tag/epoch-checked
  state engine (runtime invalidation, stale-read impossible by construction, theorem R) plus H-A (decoupled operand
  feed, bank-parallel access, the idle 1rw1r second read port) under the same 18x2 KiB macros. Measurable levers:
  reuse 4.96-6.86x op reduction; A0 feed <= 0.8 MAC/cycle today. Needs a fresh novelty check against hardware
  streaming accelerators (ACCO-class) and full-text reading. C2 stays in the report as a documented negative result
  (Amdahl shift + GAP dominance), which is itself a defensible research finding.
- **Alt-2: H-A only** (high-utilization memory/feeding architecture study), the spec's named fallback topic.
- **Alt-3: keep C2** with a different model family (e.g. deeper position-sensitive heads, many-class tasks with cheap
  hierarchical bounds). Not recommended: every measured regime points the other way.

## Correction after ADR-0009, 2026-12-03

The NO_GO verdict was re-checked with the corrected (re-exported) models.

| Task | Evidence | Deployable B9/B7 | Free-bound B9/B7 |
|---|---|---|---|
| CWRU fault9, hop 128 | g0_harder_20261203T095401Z_0197052b | 0.97–1.03 | 1.12–1.17 |
| Speech kws10, hop 256 | g0_harder_20261203T095631Z_e7a20c24 | 0.92–0.95 (class certificate) | 1.03–1.08 |

Speech streaming accuracy is now 0.40 for the flat head and 0.41 for the GAP head. This is a center-label metric over every window of the concatenated streams, and many of those windows straddle two clips. Per-clip FP32 accuracy remains flat 55.6% vs GAP 44.5%.

All oracle spot checks are exact and there are 0 certificate mismatches.

**The verdict is unchanged: NO_GO for C2/H-J.**
