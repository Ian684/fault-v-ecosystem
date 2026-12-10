# LAB06 independent review: what the formal evidence proves about the 2.0 state sequencer

Run: `k5-lab06-v2-scope-review-20261210T143851Z-ae2309c0`
Hardware commit: `f7272017389aeddd950f2be43f3a36c1217891fd` (read only through `git show` / `git ls-tree`; nothing in the hardware repository was changed)
Adopted target: `contracts/fv2-pynq-k4_75.target.json` (K4_75, CAND_ID 4, PARAMS 0x90083128)
Reviewer: independent agent. It did not write this RTL or these proofs.

## 0. Short answer

The G5 formal evidence does **not** verify `fv2_seq` itself. It covers two submodules that `fv2_seq` instantiates:

| Evidence | Unit actually checked | Kind | Config checked | Adopted config |
|---|---|---|---|---|
| `sby_ring_chk_w6.log`, `sby_ring_chk_w8.log` | `fv2_ring_chk` (combinational index arithmetic) | BMC depth 1 over a purely combinational miter with all inputs free (`anyconst`). This is exhaustive within the assumptions, so it is a complete proof for that W. | W = 6, W = 8 | W = 16 |
| `sby_e2_bmc_p1.log`, `sby_e2_bmc_p4.log` | `fv2_dot_engine2` (the dot engine), **not** the sequencer. "p1/p4" is the lane parameter P = 1 / P = 4, not properties P1/P4. | BMC depth 36 from reset. Bounded only: no induction, no PDR. | AW = 6, QD = 8, P = 1 and 4, groups <= 3, outputs <= 5 | AW = 13 (`fv2_soc.sv:258`), QD = 8, P = 1, real layer sizes |
| G6 `v2/evidence/g6/formal/*` | `fv2_cert_unit` (`v2/rtl/bounds/`), a different unit | BMC depth 90 on a reduced instance. All PDR runs timed out (exit 124). | K=3, H=2, T=1 | Not instantiated in K4_75 (SEQ_CERT = 0) |

The sequencer FSM has no formal property at all. That covers command handling, EPOCH fill, INPUT/RUN/RELEASE, ring-state bookkeeping (`hi`, `slot_hi`, `rd_lo`), commit and release, cancel, and error stickiness. Its evidence is simulation only: full-stream runs against the oracle and 11 simulation mutants.

Verdict: **supported with limits**. The scope claim can be supported, but only if it is worded as in `receipt.json` `scope_statement`.

## 1. Reproduction (FORMAL_BOUNDED, done by this reviewer)

`sby` is **not installed** in WSL Ubuntu-D. Ubuntu-D does have `yosys` (0.33, git 2584903a), `yosys-abc`, `yosys-smtbmc` and `z3`. I rebuilt the SymbiYosys flow by hand: yosys `prep` → `async2sync`, `chformal -assume -early`, `formalff -clk2ff -ff2anyinit`, `setundef -anyseq` → flatten and techmap → `write_aiger -zinit`. I then ran the same engine as the archived `.sby` files, `yosys-abc ... bmc3 -F <depth>`. The scripts are `.tooling/lab06-ae2309c0/flow.sh`, `run_engine.sh`, `run_q.sh` and `smt.sh`, with sources extracted from f7272017. The SHA-256 of each extracted RTL file equals the manifest's `bitstream_sources` digests:

- `fv2_ring_chk.sv` 7a7d2f5d…
- `fv2_dot_engine2.sv` 76d27f66…
- `fv2_seq.sv` 69f28460…

| Job | Archived result | Reproduced result |
|---|---|---|
| ring_chk W=6, depth 1 | PASS | PASS (frame 0 UNSAT) |
| ring_chk W=8, depth 1 | PASS | PASS |
| mut_nowrap (W=6) | FAIL, output 3, frame 0 | FAIL, output 3, frame 0. smtbmc/z3 locates it at `ring_chk_formal.sv:37` (slot_a) and `:38` (misalign). |
| mut_unsigned (W=6) | FAIL, output 1, frame 0 | FAIL, output 1, frame 0. smtbmc locates it at `ring_chk_formal.sv:34` (over). |
| e2_bmc_p1, depth 36 | PASS | PASS (850 s) |
| e2_bmc_p4, depth 36 | PASS | PASS (1212 s) |
| engine mut_noring, depth 20 | FAIL, output 7, frame 6 (replay: line 69, P9) | FAIL, output 7, frame 6 |
| engine mut_errissue, depth 20 | FAIL, output 3, frame 5 (replay: line 65, P6) | FAIL, output 3, frame 5 |
| ring_chk W=10 / 12 / 16 (extension) | not run | inconclusive: stopped after about 32 min of solving, no verdict (F3) |
| mut_noring against a harness with only P9 / without P9 | not run | FAIL at frame 6 / **PASS** to depth 20. P9 is the only assertion that detects it. |
| mut_errissue against a harness with only P6 / without P6 | not run | FAIL at frame 5 / FAIL at frame 5. P6 detects it, and so does at least one other assertion. |

The archived evidence copies in `v2/evidence/g5/formal/` are the same Git blobs as the copies in `v2/verify/formal/{engine2,ring_chk}/`. `fv2_ring_chk.sv` and `fv2_dot_engine2.sv` have not changed between the G5 commit 4d7906d and f7272017. The archived logs therefore apply to the bitstream sources of the adopted target. `fv2_seq.sv` **did** change after G5 (+143/−27 lines in G6/G7: CERT, cancel, the registered INPUT check, xmax). Since no formal run ever covered `fv2_seq`, that change does not invalidate any formal result. It does mean the INPUT call site of the ring check was rewritten after G5.

### Vacuity and reachability witnesses (added by this reviewer)

The archived harnesses contain **no `cover` statements**. To check vacuity, I added one assertion per run of the form `assert(!(antecedent))` to a copy of each harness. FAIL then means the antecedent is reachable under the original assumptions.

ring_chk (W = 6). Every antecedent is reachable at frame 0:

- c1: non-stale window whose true hi and a lie in different 2^W blocks (real wrap)
- c2: stale because overwritten
- c3: stale because not produced yet
- c4: overwrite across a wrap
- c5: no overwrite with n < rd
- c6: the `slot_a` +cap correction branch with a live window
- c7: misalign on a live window

So the ring_chk assertions are not vacuous, and wrap really is exercised.

engine2 (P = 1, depth 36):

| Witness | Result |
|---|---|
| P4 antecedent (normal completion) | reachable at frame 12 |
| P4 with G>=2, M>=2 raw | reachable at frame 15 |
| P4 with rq and M=5 | reachable at frame 20 |
| P4 with the largest job allowed, G=3 M=5 raw | reachable at frame 26 |
| P9 antecedent | reachable at frame 6 |
| P9 with a real wrap jump (rb_addr decreases inside a ring job) | reachable at frame 7 |
| P7 antecedent | reachable at frame 7 |
| P6 antecedent | reachable at frame 6 |
| P3 antecedent | reachable at frame 11 |
| queue >= 2 | reachable at frame 11 |
| queue >= 4 | reachable at frame 13 |
| **queue >= 6 and queue == QD (8)** | **not reachable within 36 frames** (PASS) |

So P4, P9, P7, P6 and P3 are not vacuous. **P1 (`q_count <= QD`) is never exercised near its limit.**

## 2. Per-property analysis

### A. `fv2_ring_chk`, Lemma W (`v2/verify/formal/ring_chk/ring_chk_formal.sv`)

1. **Asserted** (`ring_chk_formal.sv:33-39`): `stale`, `over` and `slot_n` equal the wide-integer definitions. When the window is not stale, `slot_a` and `misalign` equal them too.
   **Assumed** (`:28-32`):
   - 1 <= cap_i, cap_o < 2^(W-2)
   - 1 <= k < 2^(W-2)
   - |T_hi − T_a| < 2^(W-2) and |T_n − T_rd| < 2^(W-2)
   - T_hi and T_n lie in a window of the wide domain
   - slot_hi_i = T_hi mod cap_i, and slot_hi_o = (T_n − 1) mod cap_o (`:13-14`)

   **Depth**: `depth 1` (`ring_chk_w6.sby:3`, `ring_chk_w8.sby:3`). The DUT is combinational and every input is `anyconst`, so one frame is exhaustive. This is a complete proof **for W = 6 and W = 8 under these assumptions**. It is not a sequential proof of anything.
2. **Config**: W = 6 and W = 8. The adopted target uses W = 16 (PARAMS bits [30:24] = 16). W = 16 relies on the paper argument in `v2/spec/theorem_R.md:74-83`. That argument is plausible, and the RTL computes only differences, so the logic is width-uniform. It is not mechanised at 16.
3. **Vacuity**: the assumptions are satisfiable and the interesting regions (wrap, both kinds of stale, the slot correction, misalign) are reachable (witnesses c1-c7). The assertions are not vacuous.
4. **Mutants**: two, both non-equivalent and both killed.
   - `mut_nowrap` drops the +cap correction (diff at `fv2_ring_chk.sv:31`). It is killed by the slot_a and misalign assertions.
   - `mut_unsigned` drops the sign test of `over` (`:28`). It is killed by the over assertion.

   No mutant targets `stale` (`:27`) or `slot_n` (`:32`). The archived logs say "did not produce any traces", so which assertion killed each mutant was not recorded in the archive. I recovered it with smtbmc.

### B. `fv2_dot_engine2`, P1-P9 (`v2/verify/formal/engine2/engine2_formal.sv`)

1. **Asserted** (`:61-76`):
   - P1: queue <= QD
   - P2: in-flight <= QD
   - P3: write payload stable while stalled
   - P4: a completed job wrote exactly M (or ceil(M/4)) words and issued G·ceil(M/P) B reads
   - P5: no access while idle
   - P6: an error job makes no access
   - P7: no access after abort
   - P8: accept/done pairing
   - P9: ring-mode B reads stay inside [b_lim − b_wrap, b_lim)

   **Assumed** (`:27`): only groups <= 3 and outputs <= 5. Everything else is `$anyseq` every cycle, including malformed descriptors, abort, `w_ready` and read data.
   **Depth**: BMC, 36 frames from reset (`e2_bmc_p1.sby:3`). No induction.
2. **Config**: AW = 6 and QD = 8 (`:12`), with P = 1 and P = 4. The adopted target uses P = 1 and QD = 8, which match. AW = 13 and real layer sizes (Cout up to 2047, many groups) are outside the checked domain.
3. **Vacuity**: the P3, P4, P6, P7 and P9 antecedents are reachable, including one completion of the largest permitted job at frame 26. Only about 10 cycles remain after that first completion, so P4 is checked on very few back-to-back jobs. P1 and P2 are not vacuous in form, but the queue never gets above 5 of 8 entries within the bound, so the full-queue backpressure path is **not exercised**.
4. **Mutants**: two, both non-equivalent and both killed.
   - `mut_noring` removes the ring wrap of `rb_addr`. It kills P9 (line 69).
   - `mut_errissue` sets `issuing` on a validation error. It kills P6 (line 65).

   No mutant targets P1, P2, P4 counting, P5, P7 or P8.

### C. `fv2_seq` (the sequencer)

1. Nothing is asserted. There is no harness, `.sby` file or log that instantiates `fv2_seq` (`git grep fv2_seq` over `v2/verify` and `v2/evidence` finds only synth reports, INDEX and G7 counts).
2. to 4. Not applicable. The evidence is SIM only: G5/G6 stream runs at W = 9, 10 and 16 against the full-recompute oracle, plus 11 simulation mutants s1-s11 (`v2/evidence/g6/state/mutants_seq_result.txt`), all killed. Those mutants were run at W = 9/10, P = 1.

### D. G6 formal (`v2/evidence/g6/formal/`)

This concerns `fv2_cert_unit`, not the sequencer.
- PDR (`prove_*`) timed out for s0, s1 and mut_norelease (exit 124, `cert_prove_result.txt`).
- BMC on the SMALL instance reached frame about 83 before timing out (`cert_bsmall_result.txt`).
- `bsmall_mut_norelease` **survives** BMC depth 90 (PASS), so that mutant is not killed by any completed run. `mut_nonstrict` is killed.
- `cert_formal_result.txt` is empty.

None of this is in the adopted board image (see F7).

## 3. Adopted-target check

`fv2_board_impl.sv:19,108` packs PARAMS as {CPU_REQ_DEC, SEQ_W[6:0], SEQ_QD[7:0], SEQ_P[2:0], CPU_REQ_REG, SEQ_CERT, V1SOC, IN_AW[4:0], OUT_AW[4:0]}. Decoding 0x90083128:

| Field | Value |
|---|---|
| CPU_REQ_DEC | 1 |
| SEQ_W | 16 |
| SEQ_QD | 8 |
| SEQ_P | 1 |
| CPU_REQ_REG | 1 |
| **SEQ_CERT** | **0** |
| V1SOC | 0 |
| IN_AW | 9 |
| OUT_AW | 8 |

The manifest's `board.generics` (CAND_ID:4, CPU_REQ_REG:1, CPU_REQ_DEC:1) leave SEQ_CERT at its default of 0 (`fv2_board_impl.sv:23`, `fv2_soc.sv:14`). In `fv2_seq.sv:207-216` (`generate if (CERT_EN)`), CERT_EN = 0 replaces `fv2_cert_unit` with constant ties, and `fv2_seq.sv:290` rejects CERT entries as BADCMD. **The claim is confirmed: the certificate path is not in the adopted image.**

## 4. Findings, ranked by severity

**F1 (HIGH, scope): no formal evidence for the sequencer itself.**
- Files: `v2/verify/formal/engine2/engine2_formal.sv:11-21` (DUT is `fv2_dot_engine2`); `e2_bmc_p1.sby:12-15`; no harness for `v2/rtl/state/fv2_seq.sv:33-402`.
- What it means for a scope claim:
  - "The state sequencer is formally verified" is **not supported**.
  - "p1/p4 BMC" refers to the engine at P = 1 and P = 4.
  - Ring bookkeeping invariants are SIM-only. These are: slot_hi ≡ hi mod cap (`fv2_seq.sv:305,357,384-385`), Invariant I, rd_lo maintenance (`:298,357,364,371,395`), the end-of-run compare (`:360`) and cancel/abort draining (`:276-278,389-397`).
- The one wrap bug already found (the `:360` compare) was caught by simulation at W = 9, not by formal.

**F2 (HIGH/MEDIUM): the Lemma W preconditions are assumed, not enforced or proven at the call sites.**
- Files: `ring_chk_formal.sv:28-32`; `fv2_seq.sv:85,108` (`r_cap` accepts up to 2^(W−1)−1 although the proof assumes < 2^(W−2)); `fv2_seq.sv:94,119` (k is 16 bits); `fv2_seq.sv:298` (RELEASE writes `rd_lo <= cmd_arg` with no check against hi); `fv2_seq.sv:292-295` (RUN may ask for up to 2^(W−1)−1 positions).
- Where the bounds are argued: `theorem_R.md:85-88` argues they hold "in operation" (in-order processing, the OVERWRITE check, and "the planner keeps cap below 2^(W−2)"). That argument is a paper or software obligation. It is not checked by RTL assertions or a sequential proof.
- Consequence: a RELEASE beyond hi, or an oversized cap, can put `|n − rd_lo|` outside the proven range. In that case OVERWRITE and STALE are not guaranteed to match the true-integer definitions.
- Scope claim: ring checks are correct **conditional on** software-respected bounds.

**F3 (MEDIUM): width gap.**
- Files: `ring_chk_w6.sby:12`, `ring_chk_w8.sby:12` (W = 6/8) versus SEQ_W = 16 in PARAMS.
- `fv2_ring_chk.sv:11` itself says "proven for W = 6".
- I attempted the unchanged harness at W = 10, 12 and 16 (`.tooling/lab06-ae2309c0/out/ring_chk_w{10,12,16}.*`). The netlists were 35.6k, 41.0k and 53.4k cells. After about 32 minutes of `bmc3` solving on frame 0, none had produced a verdict, so I stopped them. They are **inconclusive**. For comparison, W = 8 finishes in 37 s. The same SAT-based exhaustive check therefore does not scale to the deployed width as-is.
- Scope claim: "Lemma W mechanised at W = 6, 8; W = 16 by the width-uniform argument in theorem_R §4 and W = 16 stream simulation".

**F4 (MEDIUM): engine BMC is shallow, small-instance and bounded only.**
- Files: `engine2_formal.sv:12` (AW = 6), `:27` (G <= 3, M <= 5), `e2_bmc_p1.sby:3` (depth 36, no `prove` mode).
- My witnesses show the first normal completion at frame 12, and the largest permitted job completes only at frame 26.
- The queue never exceeds 5/8 within 36 frames (queue >= 6 unreachable), so P1 and P2 are never tested at the QD boundary.
- Scope claim: "engine safety properties hold for all behaviours up to 36 cycles after reset on an AW = 6, G <= 3, M <= 5 instance". This is not an unbounded or full-size guarantee.

**F5 (MEDIUM): no cover statements; vacuity rested only on mutant kills.**
- Files: `ring_chk_formal.sv` and `engine2_formal.sv` (whole files), which have no `cover`.
- Before this review, non-vacuity was shown only for the assertions killed by the four mutants (ring_chk lines 34/37/38; engine lines 65/69).
- This review adds the reachability witnesses in section 1. Those should be adopted into the harnesses as `cover` properties.

**F6 (LOW/MEDIUM): thin mutant set for formal.**
- Two mutants per harness, and all four are killed.
- Nothing attacks ring_chk `stale` (`fv2_ring_chk.sv:27`) or `slot_n` (`:32`), or engine P1, P2, P4, P5, P7 or P8.
- Archived logs carry no traces ("did not produce any traces"). Kills are attributed by the archived replay script (engine) and confirmed by assertion isolation in this review, or attributed by this review's smtbmc run (ring_chk).
- Formal mutants for LAB06's "≥8 non-equivalent mutations" count should be counted as **4** (2 ring_chk, 2 engine), all non-equivalent and killed. G6 mut_norelease is **not** killed.

**F7 (LOW, manifest wording): "certificate unit" listed in the board target.**
- `contracts/fv2-pynq-k4_75.target.json:217` (`scope_limits`) says the K4_75 target includes the "certificate unit", and `bitstream_sources` lists `v2/rtl/bounds/fv2_cert_unit.sv`.
- With SEQ_CERT = 0 the unit is elaborated out (`fv2_seq.sv:207-216`).
- The file is read by the build but is not hardware in the image. The wording should say "certificate unit source compiled but disabled (SEQ_CERT=0)".
- G6 cert formal evidence is therefore irrelevant to the board scope.

**F8 (LOW, documentation drift).**
- `fv2_seq.sv:7-8` says the comparisons are exact while every live distance is below **2^(W−1)**, but the proved lemma assumes **2^(W−2)** (`fv2_ring_chk.sv:11-13`, `ring_chk_formal.sv:4`, `theorem_R.md:74`).
- `fv2_ring_chk.sv:11` says W = 6 only, while W = 8 was also run.
- INDEX labels EV-G5-FORMAL "FORMAL_BOUNDED (depth 36)" correctly for the engine. Anyone citing it for the sequencer is mis-citing.

**F9 (INFO): toolchain provenance.**
- The archive ran `sby` inside a LibreLane container (paths `/w/...`; the yosys version is not in the archived logs).
- This reproduction used Yosys 0.33 + ABC bmc3 without sby. The problem sizes match the archive (ring_chk: archived PI/PO/Reg = 91/5/80, here 92/5/80; engine P = 1: 1863/11/1483 versus 1886/11/1483). The verdicts, failing outputs and failing frames are identical.

## 5. Safe scope statement

See `receipt.json` → `scope_statement`.
