# ADR 0043: INT04 and O02 on fv2-pynq-h2t-k4_62, ready for one owner board session

Date: 2026-12-19. Status: accepted for RTL. The runner change was approved by the owner the same day (「我核准改動」,
`evidence/owner-approval-20261219-runner-h2t`; no independent code review) and replaced `v2_board_run.py`
(sha256 `548b17b7…`, added to `REVIEWED_RUNNERS`). At that point only the owner session remained (now complete,
see ADRs 0044 and 0045).

## Context

The owner asked to finish INT04 and O02 up to the point where a board session only needs the board password
(「直接做完INT4 O02到可以上板，我到時候要看到我只要過來輸入密碼」).

- **INT04 (Scenario C on 2.0).** The scenario is two AI streams plus one non-AI task under FaultOS, with outputs
  equal to the standalone runs and a legal recovery. It was blocked on H2: one sequencer holds one model's
  configuration and ring state, and every switch would need an EPOCH, which zero-fills both streams.
- **H2T-4 registers.** H2T-4 added context restore registers and an EPOCH ring mask (h2t_arch v0.5.0 §6.2). The
  staged target `fv2-pynq-h2t-k4_62` (ADR 0041/0042, hardware `80e8693`) already carries them.
- **O02.** It passed only on the H2T-1 core testbench (ADR 0039), not through a board path.

## Decision

### INT04: two models share one sequencer through context save/restore (RTL)

1. **Shared placement.** `packages/fault-cc/colink_v2.py` runs the bound `fv2c.py` unchanged, once per model. Each
   model's layout starts where the previous one ended, so all blobs are disjoint. The script checks that again
   from the blob lists, merges the images, and renames each header's symbols (`FVA_`, `FVB_`). kws10_gap
   (model A) and pu3_gap (model B) fill DMEM exactly up to the 4 KiB firmware region.
2. **Context layer.** `packages/fault-os/fault_os_seq_ctx.{h,c}` keeps one image per model: hi, slot_hi and
   rd_lo of every ring, the EPOCH mask and the CERT maxima. A switch happens only when the HAL is free,
   error-free and the sequencer idle. It saves the loaded model, writes the next model's configuration list, and
   restores its image. Frames stay resident and are never copied. `fv_os_seq_recover()` under a bound model
   issues an EPOCH with that model's mask.
3. **Firmware.** `examples/v2-int04/main.c` runs two AI tasks and one checksum task under the cooperative
   scheduler.
   - Every submit binds the task's model, so the sequencer switches between jobs whenever the other task got the
     HAL first.
   - Input hops are taken in a fixed turn order, so the input stream does not depend on the interleaving.
   - Model B injects a STALE error at hop 5 and recovers with its own mask.
   - `-DSOLO` runs A to completion, then B.
4. **Oracle.** `tests/run_v2_int04.py` judges every model against `stream_v2` on its own samples: A without a
   restart, B restarting at hop 5. The checksum is computed in Python. This oracle is independent of the
   firmware and the RTL.

### O02 through the PL wrapper

`packages/fault-os/h2t/preempt_board.S` is the ADR 0039 kernel. It reports each tick (task, mepc, latency) and the
results through stream IO instead of a simulator trace. `tests/run_o02_board.py` runs it through the target's
loader and judges it independently:

- the results;
- round-robin order;
- each mepc inside the interrupted task's ELF range;
- at least one tick inside a compute loop;
- at least one tick on a task that already published and only spins.

### Board session

> Historical note. The owner approved the runner in `evidence/owner-approval-20261219-runner-h2t`.
> The candidate and its test below were retired. ADR 0044 records the relay session and ADR 0045
> records activation of the target, superseding the pending steps and status below.

- **Runner.** The device runner accepts a bundle for either locked target and loads that target's own approved
  bitstream from its own root-owned directory. Both targets have the same identity registers.
- **Not self-approved.** The author did not add the change to `REVIEWED_RUNNERS`; auto mode refused that, which is
  correct. It was initially a candidate, `packages/fault-sdk/v2_board_run_h2t_candidate.py`, pending review by
  someone other than its author. `tests/test_v2_board_runner_candidate.py` limited its diff to target selection.
- **Board cases.** `tests/run_v2_board.py --target fv2-pynq-h2t-k4_62` runs 20 cases: SDK, 12 NN, 3 OS, OS-seq,
  INT04 interleaved and solo, and O02. Each case's bundle comes from its pinned RTL receipt. The OS-seq load lists
  were copied into `k9-h2t-board-inputs-20261219` and bound by the receipt's `load_sha256`.
- **Refusal.** The script refused this target until the reviewed runner supported it.
- **Session kit.** `tests/make_board_session.py` stages one session:
  - the reviewed runner;
  - both bitstreams, checked against their locks;
  - install and revoke scripts that share one SSH login (ControlMaster);
  - `session.ps1`.

  The session runs in this order:
  1. session key;
  2. install: the owner types the password to log in and for sudo;
  3. H2T cases;
  4. REL01 profile with `--board` from a clean checkout;
  5. revoke (in `finally`): the owner types the sudo password;
  6. delete the key.

## Evidence

| What | Receipt | Result |
| --- | --- | --- |
| INT04 RTL | `k8-v2-int04-20261219T150141Z-9d5966e7` | Interleaved, on both boots: all 6 + 12 hop records equal the standalone reference, records interleave, 12 context switches, B's error reported once, the other model refused until recovery, mask = B's rings, checksum and end marker right. Solo: the same records, 2 switches. 7/7 mutants change the output or stop the run. |
| O02 board path | `o02-board-path-20261219T145639Z-396e8c52` | On both boots: results equal the reference, 12 ticks in order, 5 interrupts inside a compute loop and 7 while spinning, latency 324–329 cycles including the 31 register saves (bound 512). The CORRUPT and NO_ADVANCE controls fail. |
| Board pipeline, offline | `python -B tests/dry_h2t_board.py` | All 20 cases PASS from JSONL synthesised from their RTL runs. Flipping a result word fails every case. No board access. |

### Kept failed runs

- `k8-v2-int04-20261219T144842Z-dc25c8c6`: RELEASE index not masked to 16 bits, so the HAL refused it. The bound
  fw2 masks it.
- `…144933Z-885eea8d`: solo switch count expected 1. Init leaves B loaded, so the correct count is 2.
- `…145043Z-9bc5eda1`: the mutant "switch while a job is outstanding" was not detected. The check is defensive
  on this target: the CPU stalls on DMEM while the sequencer runs, so no task executes during a job. It was
  replaced by "image saved into the next model slot".
- `…145639Z-0115c3ab`: a mutant label with an apostrophe broke `wslpath`.

## Limits

- **Non-AI task.** It runs between sequencer jobs, never during one. The CPU stalls on DMEM while a job runs; CPU
  DMEM access during jobs was not planned (hardware ADR-0032, H3).
- **Invariant I.** Hardware does not check it after a restore. The layer restores exactly what it saved under the
  same configuration.
- **EPOCH mask.** With 4 + 4 rings on NR = 5, each model's configuration covers all of its own rings only. The mask
  is exercised and read back, but an all-rings EPOCH would behave the same here.
- **CERT maxima.** They are saved and restored but read zero (SEQ_CERT = 0).
- **INT04 status at the time.** The row's pass condition asks for the real board, so INT04 stayed PARTIAL until the session.
- **O02 status.** It is already PASS on SIM and stays PASS. The board run adds board evidence.
- **The original board session plan required two owner steps (historical).**
  1. Accept the candidate runner, after an independent review or by the owner's own approval.
  2. Run the session and type the board password.
