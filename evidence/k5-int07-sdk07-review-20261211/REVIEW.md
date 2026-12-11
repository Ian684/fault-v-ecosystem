# Independent review: INT07 and SDK07 after the 2.0 board session of 2026-12-11

Reviewer: independent agent. Read-only on tracked files. Repo HEAD 194d0be.
Spec authority: frozen spec §16.1 (INT07, SDK07), plus the clauses they point to: §5 SDK item 5 (line 199), Board Runner (line 370), the real-board flow (line 523), OS "reset 後舊 handle/epoch 被拒絕" (line 297), and the 2.0 contract `contracts/fv2-pynq-k4_75.target.json` ("epoch restarts at reset"; "each segment starts from reset + boot (new epoch); hop index restarts at 0").

## What I verified

| Check | Result |
| --- | --- |
| `files_sha256` of k7-...011249Z-6a1dfc76 (32 files), k8-...bitstream-negative-...011718Z-41cc905b (2), k7-...011901Z-ee95def9 (2) | All match. No extra unlisted files |
| Receipt hash of 011249Z vs the pin in `tests/run_v2_board_reaudit.py` (7d5229e3...) | Matches |
| `packages/fault-sdk/v2_board_run.py` sha256 vs `runner_sha256` recorded on the board in all three board receipts | All are 3c6af13f..., so the reviewed source is the installed runner |
| Re-audit k7-v2-board-reaudit-...011935Z-ade5b70f | exit 0. Covers 3 board receipts x 16 cases. The 7 record-tamper controls behave as expected. CLI rebuild matches for 13/13 compiled cases |
| My own offline control (scratch script, nothing committed) | I replaced both epoch cases' board records with the no-restart (stale continuation) reference, with consistent count and CRC. The audit returns FAIL for pu3_gap-epoch (24/40 hops match) and kws10_primary_flat-epoch (11/20). The real records PASS |

## Findings

### High
None.

### Medium

**M1. The board "epoch mismatch" control is not the contract's epoch, and it rejects nothing on the device side.**
- `EPOCH_AT` is a compile-time firmware flag (`lower_v2.variant` returns `-DEPOCH_AT=at`). The firmware restarts its own state at hop 21 (or 11) inside one boot. The hop index does not restart: the audit requires index == h for all 40 hops. The contract defines a 2.0 epoch as reset + boot, with the hop index restarting at 0. So the board case shows in-run state invalidation. It does not show a reset-boundary epoch.
- `epoch_mismatch_rejected` adds no discriminating power. `plan()` requires `wrong[e:] != reference[e:]`, and `wrong[:e] == reference[:e]` holds by construction. Under those conditions, "all hops match the reference" already implies the field is true. My control confirms this: the forged stale records fail on the plain reference comparison alone.
- What is meaningful: real board records equal the restarted reference and differ from the continuation. The board therefore did not reuse stale accumulator or ring state across the restart, and the host judgement would catch an implementation that did. That is real evidence for the stale-state half of "epoch". It is not a refusal of an incompatible-epoch artifact or of stale results across a reset.
- Not exercised on the board: the case INT07's "拒絕 stale results" and spec line 523 describe. An epoch is interrupted with records still pending, the SoC is reset, and no record from the old epoch may be delivered. This exists on RTL only (k7-v2-stream-state-20261210T142627Z-1f449586, three scenarios). The two boots per run do cross a reset (`CTRL=2`), but boot 0 always runs to completion with exactly `results` words read. So nothing was pending when the reset happened.
- Wording risk: b2450c0 says "both epoch cases rejected as a continuation of the old epoch". That reads as a device or system rejection. It is a host-side judgement that follows from the reference match.

**M2. SDK07 lock, timeout and recovery are present in the runner code but have never been triggered, on the board or in tests.**
- Lock: `fcntl.flock(LOCK_EX|LOCK_NB)` on `/run/lock/fault-v-board.lock`. No contention attempt exists in any receipt, and `tests/test_v2_board_runner.py` has no lock test. On contention, `BlockingIOError` (an `OSError`) leaves only the generic "rejected: file access failed" message.
- Timeout: the 0.1 s per boot-write deadline and `DEADLINE_S=120` never fired. No receipt has an `end ok=false "deadline ..."` record, and no unit test covers them.
- Recovery: the only physical recovery on 2.0 is "refused before programming, then the next run PASSes" (011718Z then 011901Z). That is recovery from a refusal. It is not recovery after a timed-out or failed run whose SoC state is unknown, and not "stop" (spec line 199 "timeout、stop/recovery"). The v1 K4 physical recovery (DOT4 retry) is a hardware-error recovery inside firmware, not transport recovery.

**M3. SSH host-key verification is implicit on 2.0, and cleanup after this session is not recorded.**
- `tests/run_v2_board.py` passes `-i key -o BatchMode=yes -o ConnectTimeout=10` only. That is not insecure: with BatchMode, the default "ask" refuses both unknown and changed host keys. But it depends on the WSL user's ssh_config and a known_hosts entry of unknown provenance. The v1 script (`run_k4_board_once.sh`) pins `UserKnownHostsFile` and sets `StrictHostKeyChecking=yes`. Spec line 370 asks for "嚴格 SSH host key".
- ADR 0024 step 4 (remove the key, owner removes the sudoers rule and runner) is recorded for 2026-12-10 only. Nothing records whether the 2026-12-11 key, rule and runner were removed. `run_v2_board.py` also never removes the remote `/home/xilinx/fv2_run_*` folders; only the bitstream-negative script does.

### Low

- **L1.** Bitstream control scope: one tamper type (one byte appended to `fv2.bit`). `fv2.hwh` tamper and a well-formed but different bitstream were not tried. The check is a generic SHA-256 over both files, so one tamper is enough for the mechanism. The restore run (011901Z) does not record the installed bit hash; restoration is inferred from the runner's own hash check passing.
- **L2.** "Refused before programming" is proven by code plus record, not by PL readback. The runner raises `Rejected` in the hash loop before `Overlay()`. The receipt is exactly `begin`,`end` with that message and no `identity` event. Any failure inside `Overlay()` would have logged an exception type name instead. With source and installed hash bound, this is sufficient. No PL identity readback after the refusal shows which overlay remained loaded.
- **L3.** The lock file is opened by root with `open(..., "a")` in world-writable `/run/lock`, without `O_NOFOLLOW`. `xilinx` can pre-create the file or hold the lock (denial of service only). Symlink abuse depends on `fs.protected_symlinks` (default on). Recommend `O_NOFOLLOW|O_CREAT` and a fixed "board busy" refusal.
- **L4.** Remote command strings interpolate board-returned text (`rm -r {folder}`, after a prefix-only check). The input is board-controlled, so the risk is low, but `shlex.quote` and a strict regex would cost nothing.
- **L5.** INT07's current limitations cell contains stale, contradictory sentences ("Bitstream and physical epoch mismatch remain", "Formal target adoption ... remain open", "Adopted-target epoch checks remain open") next to newer text. It must be rewritten whatever the status.
- **L6.** The 9ddfa06 self-test ("the no-epoch judgement FAILs") is only in the commit message, with no archived receipt. My scratch control reproduces it, but it should be a committed control in the re-audit.

## Item-by-item coverage

### INT07 (不相容 firmware/bit/contract/model/epoch、超限、取消/逾時、loader/unsupported，拒絕 stale results)

| Item | Evidence | Level |
| --- | --- | --- |
| firmware / contract / model incompatibility | k8-negative-20261207T034944Z, transport negatives, k8-negative-20261210T092057Z | v1 CLI over real artifacts |
| bitstream | v1: modified K4 bit rejected before prepare. **2.0: k8-...011718Z: the installed fv2.bit was altered by the owner, the runner refused before programming, then restore and PASS** | **2.0 board, closed** |
| epoch | 2.0 RTL reset-epoch (three scenarios). 2.0 board in-run restart: records equal the restart reference and differ from the continuation | in-run part on 2.0 board; reset-boundary part RTL only |
| over-limit | v1 budget/step controls; 2.0 runner size limits (POSIX unit tests); tampered bundles refused (k6-v2-bundle) | offline |
| cancel / timeout | v1 physical K4 recovery; Studio timeout/cancel | v1 / host |
| loader / unsupported | v1 loader rejections; lower_v2 REFUSED/UNSUPPORTED | offline |
| stale results | host: bundle-bound audit rejects other-bundle records (re-audit control); O_EXCL unique receipts. RTL: interrupted-epoch records not delivered after reset | not on board across a reset |

**Verdict: stays PARTIAL.** Bitstream mismatch is now closed on the 2.0 board. Exact missing item: one physical 2.0 reset-boundary stale-record control. The installed runner and the single sudo rule can do it without owner changes:
1. Run a stream bundle whose manifest `results` is smaller than what the firmware produces (for example the first half of pu3_gap), so produced records stay unread in OUT_FIFO when the runner resets the SoC (`CTRL=2`).
2. Show that boot 1, and the next run's boot 0, deliver only new-epoch records: hop 0 first, matching the reference, OUT_COUNT/CRC equal to the words read, none of the abandoned records.
3. Archive a committed synthetic stale-continuation control (L6).

If the owner instead rules that the RTL reset-epoch evidence suffices for the reset boundary, PASS is supportable only with the sentence marked "if PASS" below.

Required limitations sentence (PARTIAL):
> 2.0 bitstream mismatch closed on the board: the owner altered the installed fv2.bit and the reviewed runner (3c6af13f) refused before programming (begin/end only, no PL identity, no boot); after restore the SDK case passed (k8-v2-board-bitstream-negative-20261211T011718Z-41cc905b, k7-v2-board-20261211T011901Z-ee95def9). The 2.0 board epoch cases restart state inside one boot by a firmware flag (EPOCH_AT): both boots' records equal the restarted reference and differ from the no-restart continuation (k7-v2-board-20261211T011249Z-6a1dfc76); this is a host judgement, not a device-side refusal. Records abandoned by an interrupted epoch are withheld after reset on RTL only (k7-v2-stream-state-20261210T142627Z-1f449586). Remaining: a physical 2.0 reset-boundary stale-record control (unread records left in OUT_FIFO, reset, only new-epoch records delivered). v1 firmware/contract/model/trace/budget/rounding rejections and K4 physical recovery as before.

Required limitations sentence (if PASS):
> ...same first two sentences...; the reset-boundary stale-record case is evidenced on 2.0 RTL (three scenarios) and was not repeated on the board; the board's two boots per run cross a reset only after complete runs.

### SDK07 (host/board transport capability、prepare/ingest、lock/timeout/recovery、secrets/SSH safety，固定 ROM 限制明示)

| Item | v1 | 2.0 | Status |
| --- | --- | --- | --- |
| transport capability | offline UART packet = original, two RTL boots; fixed-ROM capability reported | runner over scp + one sudo rule; 3 sessions, 16 cases x 2 boots, raw JSONL | evidenced |
| prepare / ingest | prepare/ingest, five rejections, exclusive folders | `fv v2 board-prepare/board-ingest` reproduce the board bundle; three tampered inputs refused; re-audit CLI rebuild 13/13; bundle-bound ingest | evidenced (offline over real board records) |
| lock | exclusive output folders (offline) | flock in runner, never contended | **not evidenced** |
| timeout | none physical | 0.1 s write / 120 s deadline in code, never fired | **not evidenced** |
| recovery | K4 in-firmware retry (hardware) | SoC left in reset (code); refusal followed by PASS | partial (no recovery after a failed or timed-out run; no stop) |
| secrets / SSH | pinned known_hosts, StrictHostKeyChecking=yes | key auth, BatchMode, narrow sudo, no password, fixed-text refusals; host key implicit; 12-11 cleanup unrecorded | mostly evidenced (M3) |
| fixed-ROM limits stated | FIXED_ROM refusal (k6-sdk-transport), K0/K2/K6 docs, ADR 0001/0017 | n/a | evidenced |

**Verdict: stays PARTIAL.** Exact missing items, all doable in one session with the installed runner:
1. **Lock contention:** hold `/run/lock/fault-v-board.lock` (for example `flock` as xilinx), invoke the runner, and show refusal with no receipt and no PL access. Add a POSIX unit test with fake pynq.
2. **Timeout + recovery:** a stream bundle whose `results` exceeds what the firmware produces. Expect `end ok=false "deadline after N results"`, runner exit 1, SoC left in reset. The next normal run must PASS.
3. Pin the host key in `run_v2_board.py` (`UserKnownHostsFile` with a recorded fingerprint, `StrictHostKeyChecking=yes`), and record key, sudo rule and runner removal for the 2026-12-11 session.

Required limitations sentence:
> Transport (v1 offline UART bundle; 2.0 reviewed root-owned runner 3c6af13f behind one NOPASSWD rule, 3 board sessions), prepare/ingest (v1 and 2.0 bundles reproduced and bound to raw board JSONL; tampered inputs refused) and fixed-ROM refusal are evidenced. The 2.0 runner's board lock, write timeout and 120 s deadline exist in code but have not been triggered on the board or in tests; the only physical 2.0 recovery shown is a refused run followed by a passing run. SSH uses key auth with BatchMode and no password, but the 2.0 harness does not pin the host key (v1 does). Remaining: a board lock-contention refusal, a deadline/timeout run with SoC left in reset and a passing follow-up run, host-key pinning, and recorded key/sudo cleanup for the 2026-12-11 session.

## Overclaim risks to avoid
- Do not call the epoch cases a device or system "rejection". Do not call them the contract's (reset) epoch.
- Do not cite the two boots per run as stale-result evidence: they cross a reset only after complete runs.
- Do not list "lock/timeout/recovery" as evidenced for 2.0 on the basis of runner source alone.
- Board clock reads 2026-09-24; cite host UTC (recorded) for dates.

## Re-review (2026-12-11, after commit 653e88c)

New evidence: `k8-v2-board-controls-20261211T013253Z-c65a8ccb` (exit 0), produced by `tests/run_v2_board_controls.py`. The failed first attempt `k8-v2-board-controls-20261211T012758Z-f1b4f4b1` (exit 1) is kept. `tests/run_v2_board.py` now pins the host key (`tests/v2_board_known_hosts`, ssh-ed25519, `StrictHostKeyChecking=yes`, `IdentitiesOnly=yes`) and removes each uploaded folder.

### What I verified
- All `files_sha256` entries in both control receipts match their files, with no unlisted extras. Runner hash recorded on the board: 3c6af13f, the reviewed source.
- **Failed attempt 012758Z is consistent with the stated cause.** Every runner exit there is 0, including the deadline run whose JSONL ends `ok=false`. The control script appends `echo rc=\$?`, so the earlier `$?` was evidently expanded locally. Its reset-boundary judgement treated OUT_COUNT as words read. The raw board data match the passing run: same consumed/pushed counts, same first hop, same deadline message. So the pass is not a lucky rerun: the board behaved the same and only the judgement was corrected. Keeping the failed attempt is correct.
- **reset_boundary (INT07): meaningful, closes M1.**
  - pu3_gap: K=3, so a record is 5 words; hop is 64 samples = 16 words. The bundle requests 50 words (10 hops) while 384 input words are offered. In each boot the firmware consumed 288 words and OUT_COUNT is 65 (13 hops), so 15 written words (hops 10 to 12) were unread when the runner set `CTRL=2`.
  - Boot 1 then delivered hop 0 first, and hops 0 to 9 equal `stream_v2` exactly. Had any abandoned record survived the reset, the first word read would have been header 0xF200000A, and the audit would FAIL.
  - The OUT_COUNT bound (count <= 288 // 16 * 5 = 90) rejects a counter carried over from the previous boot (130).
  - Caveat: "OUT_COUNT counts words written" is inferred from this measurement. The contract names the register but does not define it. Either way, records produced after the last read existed at the reset.
- **lock_contention (SDK07):** a holder process held the lock, confirmed by a `lock_held` probe right before the call. The runner exited 2 with "rejected: file access failed" and created no receipt. The lock is taken before any pynq or PL access in the code. A normal SDK run passed afterwards.
  - Low: the message is generic, so attributing it to the lock relies on the probe and the code.
- **deadline (SDK07):** results = 82 against a program that produces 81. Events are begin, identity (expected ID/CAND/PARAMS, locked bit/hwh hashes), then end `ok=false "deadline after 81 results, STAT 0x90101"`, runner exit 1, no boot record. About 120 s passed between identity and end (board clock), matching `DEADLINE_S`. A normal SDK run passed afterwards.
  - "SoC left in reset" rests on the code (`finally: CTRL=0` once identified) plus the clean next run. There is no register readback.
- **Recovery:** the normal SDK case passed after each of the three controls, and after the bitstream refusal earlier. That covers recovery after a refused, a contended, a timed-out and an interrupted run.
- **Host key:** the pin closes the spec gap. Two low points:
  - The pinned key is the one trusted in earlier sessions (trust on first use), with no recorded out-of-band fingerprint check.
  - The control receipt does not record the SSH options or fingerprint used, so the receipt alone does not show that 013253Z ran with the pin. It was in the same commit.

### Remaining low items (do not block either row)
- Runner lock opened without `O_NOFOLLOW`, generic refusal text on contention, and unquoted board-returned strings in remote commands. All need an owner reinstall of the runner. They are hardening items, not correctness gaps in the evidence.
- No POSIX unit tests for lock or deadline. The board evidence is stronger, but a regression test would protect a future runner revision.
- Future board receipts should record the host-key fingerprint and SSH options.

### Verdict: INT07 - PASS supportable
Every item in the row now has evidence. Bitstream mismatch and the reset-boundary stale-record case are physical on 2.0. Firmware, contract, model, over-limit, loader and unsupported rejections have v1/offline evidence as before. Cancel and recovery have v1 physical evidence plus 2.0 refusal/recovery runs. The limitations cell must be rewritten in full (L5). Required limitations sentence:
> 2.0 board (runner 3c6af13f): the runner refused an owner-altered installed fv2.bit before programming (begin/end only, no PL identity; k8-v2-board-bitstream-negative-20261211T011718Z-41cc905b), and after restore the SDK case passed (k7-v2-board-20261211T011901Z-ee95def9). Reset boundary: pu3_gap read 10 of 13 written hops, and after the runner's reset the next boot again started at hop 0 and equalled stream_v2, so no record of the interrupted epoch was delivered (k8-v2-board-controls-20261211T013253Z-c65a8ccb; first attempt 012758Z kept, misjudged OUT_COUNT). OUT_COUNT counting words written is inferred from that measurement. The EPOCH_AT cases are a firmware-internal state restart judged on the host against the restart reference, not a device-side refusal. Firmware/contract/model/trace/budget/rounding/loader/unsupported rejections are v1 CLI and offline controls; cancel and recovery are v1 K4 physical. Runner hardening (O_NOFOLLOW lock, quoted remote strings) is pending an owner reinstall.

### Verdict: SDK07 - PASS supportable once the session cleanup is recorded; stays PARTIAL until then
- Transport, prepare/ingest, lock, timeout, recovery and fixed-ROM limits are now evidenced. Host-key pinning is in place.
- **Cleanup must be recorded before PASS, not stated as a condition.** Reasons:
  1. §16.3 allows only `NOT_RUN/PASS/FAIL/PARTIAL/BLOCKED/STALE`. There is no conditional PASS, and a PASS whose "secrets/SSH safety" part depends on a future action is a conditional PASS under another name.
  2. Until cleanup, a live agent key and a root runner rule exist on the board. ADR 0024 step 4 makes their removal part of the safety design.
  3. Recording it costs minutes and happens right after this review.

  The record should state: key line removed from `authorized_keys` (a key login now refused), key pair deleted locally, owner confirmed removal of `/etc/sudoers.d/fv2-board` and `/usr/local/sbin/fv2_board_run.py`, no `~/fv2_run_*` left.

Required limitations sentence (for the PASS, once cleanup is recorded):
> Transport: v1 offline UART bundle; 2.0 reviewed root-owned runner 3c6af13f behind one NOPASSWD rule, with pinned ed25519 host key, key auth and BatchMode, and no password. Prepare/ingest: v1 and 2.0 bundles reproduced and bound to raw board JSONL, tampered inputs refused. Fixed-ROM refusal stated and tested. On the 2.0 board, a contended lock was refused (exit 2, no receipt), a run past its deadline stopped at 120 s (exit 1, identity checked, no boot record), and a normal run passed after each and after an interrupted and a refused run (k8-v2-board-controls-20261211T013253Z-c65a8ccb). "SoC left in reset" rests on the runner code and the next clean run, not a register readback. The host key was pinned from the key trusted in earlier sessions. Session access was removed on <date> (<evidence>). Runner hardening (O_NOFOLLOW lock, specific busy message, quoted remote strings) and lock/deadline unit tests are pending.
