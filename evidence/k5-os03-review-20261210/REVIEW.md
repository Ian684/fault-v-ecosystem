# Independent review: OS03 at 2607285 (FaultOS job HAL for the 2.0 sequencer, 2.0 RTL)

Reviewer: independent review session, 2026-12-10. Read-only except this file. Hardware truth from the pinned
objects `f7272017:v2/rtl/state/fv2_seq.sv`, `f7272017:v2/rtl/soc/fv2_mmio.sv`, `f7272017:v2/rtl/soc/fv2_soc.sv`,
`f7272017:v2/spec/abi_v1.md`, `f7272017:v2/runtime/fw2/fv2_main.c`, `f7272017:v2/verify/board/tb_board.sv`.

Reviewed: `packages/fault-os/fault_os_seq.{h,c}`, `packages/fault-os/fault_os.{h,c}`, `examples/v2-os-seq/main.c`,
`tests/run_v2_os_seq.py`, evidence `k7-v2-os-seq-20261210T154800Z-ea6c5bf7` (PASS) and the three failed runs
(154550Z, 154620Z: gcc; 154658Z: halt condition only, HAL boots already equalled the expectation, sources identical
to the PASS run).

## Verdict

**Supported with limits** for the commit's narrow claim (a FaultOS HAL drives the 2.0 sequencer on 2.0 RTL with
ownership refusal, single completion, sticky error until EPOCH, drain of a cancelled owner, stale-epoch drop and
cancel marking). **OS03 should stay PARTIAL** at 2607285: the cancel path, one of the row's named items, has a
reproduced wrong-outcome bug (M1), the HAL never caused a hardware abort in the PASS evidence (M3), and stale-epoch
handling hangs a job submitted after a foreign EPOCH (M2). After M1 and M2 are fixed and a HAL-initiated abort is
observed and judged, PASS with the limitation sentence below is supportable.

## Reproduction done by the reviewer

Scratch only (`.tooling/k5-os03-review/`, git-ignored): the PASS run's sources (byte-identical to the tracked files
after CRLF normalisation), its model image, bound tools and the already-built Verilator `Vtop` of the pinned RTL;
`main.c` extended with probes (HAL unchanged). Output `.tooling/k5-os03-review/run.stdout`, both boots identical,
original 35 words unchanged in order:

| word | meaning | result |
|---|---|---|
| `c1004010` | first thing after init: HAL RELEASE job + HAL cancel (no abort possible) | DONE, cancelled, jobs 0 (correct) |
| `c2000010` | outcome of the committed F505 "cancel through the HAL" job | **DONE, jobs 1**: the cancel arrived after FC2 finished; no abort |
| `f5e00001` | committed direct register cancel | hardware abort observed (sets status 0x03 bit 4) |
| `c3004210` | same RELEASE + HAL cancel as `c1`, now after the direct abort | **ABORTED, jobs 0**: wrong (M1) |
| `c4003f10` | foreign EPOCH while the HAL is FREE, then a normal HAL RELEASE job | **owner still WAITING, never woken** (M2) |
| `c5000045` | HAL state / manager epoch / hardware epoch | FREE / 4 / 5: HAL epoch desynchronised |

## Findings

### M1 (medium) Stale status 0x03 cancelled bit makes the HAL report ABORTED for a job that ran
`fv_os_seq_service` classifies `ABORTED` as `abort_requested && !jobs && (STAT(3) & 0x10)`. In `fv2_seq.sv`
`cs_cancel` is set in `S_ABORTW` and cleared only on reset or in `S_DENSE` of a CERT entry; EPOCH does not clear it.
The 2.0 SoC target is built with `SEQ_CERT=0` (tb_board default), so after the first hardware abort the bit stays 1
until reset. Any later cancelled HAL job with `jobs_delta == 0` (INPUT, RELEASE, a RUN CONV with nothing to do) is then
reported `ABORTED` although it executed. Reproduced (`c1004010` vs `c3004210`). For INPUT this is harmful: `hi` has
advanced but the caller is told the command did not take effect; a retry double-counts frames. The HAL also
accepts cancel for commands the hardware can never abort (INPUT/RELEASE/CONV). Bit 4 of 0x03 is documented in the ABI
only as part of the certified-head output contract, so the HAL relies on undocumented per-command semantics.
Fix: refuse (or treat as mark-only) cancel for anything but RUN of a DENSE_RING/DENSE_BUF/CERT entry, and decide
ABORTED from `op == RUN && dense entry && jobs == 0 && !error` without the sticky bit.

### M2 (medium) Stale-epoch drop desynchronises the HAL epoch; later jobs are silently dropped forever
`service` drops a completion when `status >> 16 != manager->epoch`, but `manager->epoch` is only updated by
`init`/`recover`. After any foreign EPOCH, every later job, including those submitted in the new epoch, is dropped
and its owner is left WAITING with no error (reproduced: `c4003f10`, `c5000045`). The header promises "a completion
observed in another epoch than its submit is dropped", which this violates. The committed F507 test hides it by
calling `fv_os_seq_recover()` right after the drop (which issues yet another EPOCH and wipes the rings). Fix: record
the epoch at submit (`STAT(0) >> 16`) in the manager and compare against that, or put the HAL into a
"needs recover" state that refuses submits with an error instead of hanging owners.

### M3 (medium) The HAL cancel never aborted hardware in the evidence; ABORTED is untested and unguarded
In the committed F505 test the cancel is issued after `submit` returns plus the task bookkeeping; FC2 (a short
DENSE_BUF) has already finished, so the outcome is DONE with jobs 1 (`c2000010`). `spare_job` accepts DONE or ABORTED,
so the marker passes either way. The only hardware abort (`f5e00001`) is a direct register write outside the HAL and
its word is explicitly not judged. Consequently the HAL's ABORTED branch (and M1) is never executed in the PASS run, and
no mutant targets it: a mutant that always returns DONE would still pass. "HAL cancel" in the evidence means only
"completion marked cancelled exactly once".

### L1 (low) Some negative checks are vacuous with respect to tickets
F503 checks 2 and 16 (old ticket take/cancel refused) and F507 check 4 (stale take refused) run while the manager is
FREE, so `owns()` fails on the state test regardless of ticket comparison. The ticket compare is exercised only by the
intruder's `ai_id, generation + 1` take while the job is outstanding. Intruder check 1 (submit refused) tests BUSY, not
ownership.

### L2 (low) Ownership is caller-asserted identity
`owns()` compares the `fv_os_id` the caller passes; a task that passes another task's id and the current ticket
succeeds. Any code can also write the sequencer MMIO directly (the test itself does). This is inherent to a
cooperative single-address-space runtime and protects against mistakes, not adversaries; also, `submit` reads
`jobs_before` before the command store, so a foreign command still in flight would inflate `jobs_delta`.

### L3 (low) Self-reported markers
The independent oracle is real for the hop records (`stream_v2` with `epoch_at=2`, `epoch_discriminates: true`), the
init epoch 1, the post-error epoch 2, STALE cause 1 and the non-AI checksum. The F502/F504/F505/F506/F507 markers
are the firmware's own pass bitmasks compared with 0; their strength rests on the firmware checks and the four mutants.

### L4 (low) "Reset" is reboot only
Boot 2 shows epoch 1 again because the whole SoC (CPU included) is reset by the bench; no HAL state survives, so the
HAL's handling of a reset under an outstanding job is not exercised (and cannot be on this SoC). The F507 case is a
software EPOCH, not a reset. Epoch is 16 bits; an ABA after 65536 EPOCHs is theoretical.

### L5 (low) Receipt binds the image, not the sources
The receipt has `load_sha256` of the loaded image but no hash of `fault_os_seq.c`/`main.c`/`run_v2_os_seq.py`; the
link to commit 2607285 rests on the commit containing both.

## RTL semantics checked and found correct (no finding)

- Command accept: `fv2_seq_mmio` holds the store response until `cmd_valid && cmd_ready`, and `st` leaves IDLE on the
  same edge, and a new request is not accepted while `pend_cmd`/`rsp_valid`. A status read after the store therefore
  cannot see `busy = 0` for a command that makes the sequencer busy. Commands that stay in IDLE (RELEASE, CONV with
  nothing to do, any command in ERR) are complete when the store completes. `settle()` in `epoch()` is safe for the same
  reason.
- Sticky error: in `S_ERR` the sequencer consumes and ignores every command except EPOCH; the HAL refuses submits while
  `faulted` or status error, and `recover` requires FREE. Correct.
- `cancel_ok` excludes `S_DENSE` and all CONV/INPUT states; a lost cancel lets the job finish (jobs 1, DONE), which the
  HAL reports correctly. If `e_done` and cancel coincide, `cnt_jobs` is not incremented although the output was written:
  ABORTED is reported for a complete result (conservative, acceptable).
- `cnt_jobs` wrap: unsigned subtraction is wrap-safe.

## Mutants

All four are detected on both boots and each is a meaningful one-line weakening: owner check removed (AI task
collapses after the intruder steals or cancels; 8 words), sticky error not enforced (F503 = `ff`), stale epoch not
dropped (F507 = 7), single completion not enforced (AI task and F505 = `10`). Not covered: ABORTED classification (M3),
`cancelled` flag, drain (`has_owner`) branch (covered by F504 checks but no mutant), `jobs_delta`.

## Scope: what this evidence does not show

RTL (Verilator) only, no board run of the HAL; one model (pu3_flat, flat head, 5 hops); cooperative round-robin
scheduler only; one error cause (STALE); cancel only on a DENSE_BUF (FC2) job and through the HAL never in time to
abort; the hardware-abort info word is not judged; no DMA on 2.0 (DMA ownership rests on v1 K4 evidence); no CERT
build; reset is a whole-SoC reboot between boots.

## Limitations sentence required in the matrix

"2.0 (FaultOS sequencer HAL fault_os_seq on pinned 2.0 RTL, Verilator, pu3_flat, two boots, k7-v2-os-seq-20261210T154800Z-ea6c5bf7):
ownership refusal, single completion, STALE error reported once and sticky until EPOCH, drain of a cancelled owner,
stale-epoch drop and cancel marking match an independent stream_v2 expectation and four HAL mutants are detected;
RTL only, no board run of the HAL, one model, cooperative scheduler, ownership is caller-asserted; the HAL cancel
never aborted hardware in this evidence (the only abort is a direct register write, not judged), a stale status 0x03
cancelled bit can report ABORTED for an INPUT/RELEASE/CONV job after any earlier abort, and a foreign EPOCH
desynchronises the HAL epoch until recover; DMA ownership rests on the v1 K4 target only."

If M1 and M2 are fixed and a HAL-initiated abort is observed and judged, drop the last two clauses of the sentence
and OS03 PASS (with the remaining limits) is supportable.

## Re-review (2026-12-11, commit a2ee7d0, PASS run k7-v2-os-seq-20261210T155836Z-b7997d68)

Checked: `git diff 2607285 a2ee7d0` for `fault_os_seq.{h,c}`, `examples/v2-os-seq/main.c`, `tests/run_v2_os_seq.py`;
the new receipt (exit 0, `epoch_discriminates` true, hardware commit f7272017, both HAL boots equal to the expectation
with 35 words and halt status `00090101`); `sources_sha256` matches the tracked files byte for byte; the failed run
155645Z (F505 = `0c`: the HAL cancel of FC1 produced no abort, which is what led to the M3 change). Pinned RTL re-read:
`f7272017:v2/rtl/soc/fv2_mem.sv`, `fv2_soc.sv`, `v2/spec/abi_v1.md` §2.

### M3 diagnosis: confirmed
`fv2_mem_region` has `req_ready = !rst && !busy && !rsp_valid && !boot_valid && !eng_owns`, and `fv2_soc` connects
`eng_owns(seq_busy)` for both DMEM and scratchpad. ABI §2 states it in so many words: "While the sequencer is busy
(`eng_owns`) the CPU's DMEM/scratchpad requests wait (not rejected)". IMEM and the MMIO pages (sequencer, stream IO)
are not stalled. The HAL cannot get a cancel store onto the bus while the job runs: `fv_os_seq_cancel` reads the
manager (DMEM) in `owns()` before it writes `FV_SEQ_CANCEL`, and the task path from submit to cancel goes through the
workspace and stack (DMEM) as well. Every such read waits until `seq_busy` falls, so by then the job is over. A cancel
reaches a running job only from code with no data access between the command store and the cancel store; the
direct back-to-back abort in the test does this and is now judged (`F5E00001` is fixed in the expectation). On this
target, cancelling through the HAL marks the job and drains it but does not abort it. Removing the ABORTED outcome
and documenting this in the header is the correct response.
Corollary for the scope statement: while any sequencer job runs, every task that touches DMEM, the non-AI task
included, is stalled. The "interleaving" of the AI and non-AI tasks happens between sequencer commands, not during
them.

### Fixes
- **M1: fixed.** Cancel is refused unless the job is a RUN of an entry whose configured kind is DENSE_RING,
  DENSE_BUF or CERT. The status 0x03 bit is no longer read. Tested in F505 mode 2 (INPUT cancel refused, job
  completes, not cancelled) and by the mutant "cancel accepted for any job" (detected).
- **M2: fixed.** `job_epoch` is taken from `STAT(0)` at submit. F507 now submits again after the foreign EPOCH with
  no recover call and requires delivery plus `seq.epoch` equal to the hardware epoch. The mutant "epoch not taken at
  submit" (the old behaviour) is detected.
- **M3: resolved by narrowing the claim.** The abort outcome is removed, the limit is documented, and the
  hardware abort word is judged. F505 mode 1 (cancel of FC1) requires DONE, one engine job, cancelled = 1 and
  delivery exactly once. The mutant "cancel not marked" is detected.
- **L1: fixed.** The owner's previous ticket is refused for take and cancel while its newer job is outstanding
  (hop 0, step 1). The mutant "ticket not checked" is detected.
- **L5: fixed** (`sources_sha256`, harness included).
- The mutants grew from 4 to 9 and all are detected on both boots. Also new: "drain wakes a cancelled owner"
  (detected at F504).

### Remaining observations (all low)
- R1: a dropped stale-epoch completion never wakes its owner; the owner stays WAITING until something else cancels
  it (the test does this). The header says "dropped, never delivered", which is accurate, but a caller needs a
  timeout or cancel to get out. This is a documentation point, not a defect.
- R2: `submit` reads the epoch before the command store and does not check busy. If a foreign EPOCH is still
  filling at that moment, the job runs in the new epoch and gets dropped (owner WAITING). This needs direct MMIO
  use outside the HAL, which is already outside the cooperative ownership model (L2).
- R3: `kinds[]` is taken from the configuration list given to `fv_os_seq_init`. Configuration written later
  outside the HAL makes it stale. Entries 8 to 15 can be recorded although the SoC has NL = 8 and ignores config
  addresses at 0x80 and above; a RUN of such an entry fails with BADCMD anyway, so this is harmless.
- L2 (caller-asserted ownership), L3 (the check markers are the firmware's own bitmasks; the hop records,
  epochs, cause and checksum are independent) and L4 (reset on 2.0 is a whole-SoC reboot) still hold, as do the
  limits RTL only and one model.

### Re-review verdict: supported with limits. OS03 can be PASS.
Row text: "HAL-based DMA/AI ownership, epoch/stream state, cancel/drain/reset/error, unique completion". Each
element now has HAL-based evidence on at least one target. DMA and DOT4 ownership, live timeout, cancellation drain,
error with single delivery, reset and stale tickets come from the pinned v1 K4 XSim runs and two physical K4 boots
(existing row receipts). AI ownership on 2.0, epoch/stream state (STALE error sticky until EPOCH, stream restart
against stream_v2, foreign-EPOCH drop and continuation, epoch 1 after every reset), drain, cancel marking, ticket
refusal and unique completion come from the 2.0 sequencer HAL on pinned 2.0 RTL, with 9 discriminating mutants.
Mid-stream reset on 2.0 is covered by the bound fw2 firmware on RTL and the board (existing receipts, not FaultOS).
The parts that are not supported (hardware abort through the HAL on 2.0, a 2.0 board run of the HAL) are explained
by the target's architecture or stated as limits below. They are not hidden.

Required limitations sentence:

"2.0: FaultOS sequencer HAL (fault_os_seq, a2ee7d0) on pinned 2.0 RTL (Verilator, f7272017, pu3_flat, two boots,
k7-v2-os-seq-20261210T155836Z-b7997d68): owner and ticket refusal, unique completion, STALE error delivered once and
sticky until EPOCH, stream restart equal to stream_v2, a foreign EPOCH dropping the outstanding result while the next
job runs in the new epoch, drain of a cancelled owner and cancel marking; nine HAL mutants are detected. RTL only:
the HAL was not run on the board, one model, cooperative scheduler, ownership asserted by the caller. On this target
the CPU's DMEM accesses wait while the sequencer is busy, so a HAL cancel cannot abort a running job: it marks the job
cancelled and lets it finish. Only DENSE RUN jobs can be cancelled, and the hardware abort is shown only by a direct
back-to-back register cancel. Reset on 2.0 is a whole-SoC reboot (mid-stream reset verified with the fw2 firmware,
not FaultOS). DMA ownership, live timeout and the physical runs are from the v1 K4 target."
