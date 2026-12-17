# ADR 0024: 2.0 board runs operated by the agent

Status: Accepted (2026-12-10)

## Context

ADR 0022 and the approved 2.0 manifest scoped board work as "由 owner 本人操作，執行後交回原始收據；每次上板仍需 owner 個別授權". The ported 2.0 paths (ADR 0023) are verified on FaultSim and RTL only. On 2026-12-10 the owner wrote in the session:

> 上版的部分我授權給你

This is a standing authorization for the agent to perform the 2.0 board runs itself. It replaces the per-run owner operation for the locked target `fv2-pynq-k4_75` only. Hardware source, the bitstream and ABI decisions remain the owner's.

## Decision

1. Board runs use one fixed device runner, `packages/fault-sdk/v2_board_run.py`. It loads only the approved `fv2.bit`/`fv2.hwh` after copying them into a root-only directory and checking their SHA-256 against the locked manifest (c7637854…, c3b4206e…). It checks PL identity (ID 0xF2B00100, CAND 4, PARAMS 0x90083128), accepts only (address, word) loads inside IMEM, DMEM and the scratchpad, takes the shared board lock, runs two boots, writes an exclusive-create JSONL receipt, and leaves the SoC in reset.
2. Privilege is granted narrowly. The owner installs the runner root-owned at `/usr/local/sbin/fv2_board_run.py` with one sudoers rule, `xilinx ALL=(root) NOPASSWD: /usr/bin/python3 /usr/local/sbin/fv2_board_run.py *`. The agent never types a password and is never given passwordless sudo for arbitrary Python.
3. Board receipts are audited against the RTL receipts and the independent references (`stream_v2`, the SDK integer oracle), never against the runner's own output.
4. When the 2.0 board acceptance runs are done, the agent removes the `faultv_board` SSH key from the board and locally, and asks the owner to delete the sudoers rule and the installed runner.

## Consequences

- The owner installed the runner (sha256 69d358c6…) and the rule on 2026-12-10; each board session records the installed hash and the sudo rules.
- Activation (`ACTIVE`) still needs its own ADR after the board receipts pass audit.

## Evidence

| Run | Receipt |
| --- | --- |
| First board run (SDK only) | `k7-v2-board-20261210T114313Z-1247c09b` |
| 16 cases: SDK, 12 NN, 3 FaultOS, two boots each | `k7-v2-board-20261210T114342Z-2d1e9a06` |
| Audit controls (7 tampered JSONL rejected) | `k7-v2-board-audit-controls-20261210T114717Z-3753a6bf` |

The board clock reads 2026-09-24; receipts keep both that clock and host UTC.

## Closure (2026-12-10)

After activation the agent removed the `faultv-board` line from the board's `authorized_keys` (a key login is now refused) and deleted the key pair in WSL. The owner still has to remove `/etc/sudoers.d/fv2-board`, `/usr/local/sbin/fv2_board_run.py` and `~/.ssh/authorized_keys.bak`, and confirm no `~/fv2_*` files remain.

The owner confirmed on 2026-12-10 that the sudoers rule and the installed runner were removed from the board.

## Runner revision after the delta review (2026-12-10)

The REL02 delta review found that the installed runner wrote its receipt to a caller-named path as root (D1), read bundle files twice (D2) and without size or type limits (D3). The runner in `packages/fault-sdk/v2_board_run.py` now reads the bundle by fixed names, regular files only, never through a link, each once and bounded; loads the bitstream from root-owned `/usr/local/share/fv2-board/`; and writes a plain-named receipt into root-owned `/var/lib/fv2-board/`. Its tests are `tests/test_v2_board_runner.py` (POSIX). The archived board receipts were produced by the earlier runner (sha256 69d358c6…); they pass the bundle-bound strict re-audit (`k7-v2-board-reaudit-20261210T142304Z-2b881a48`). Any new board session needs a new key and the owner to install the revised runner and sudo rule.

## Third session and closure (2026-12-11)

The owner installed the revised runner (sha256 3c6af13f…) and the rule; the agent used a new key. The 16/16, bitstream-mismatch and restore runs used BatchMode with the WSL user's existing known_hosts entry; the board host key was pinned (`tests/v2_board_known_hosts`, StrictHostKeyChecking=yes) from the controls run and for the cleanup. Runs: 16/16 again (`k7-v2-board-20261211T011249Z-6a1dfc76`), the bitstream-mismatch refusal (`k8-v2-board-bitstream-negative-20261211T011718Z-41cc905b`), and the reset-boundary, lock-contention and deadline controls (`k8-v2-board-controls-20261211T013253Z-c65a8ccb`). Closure (`k9-v2-board-cleanup-20261211`): the agent removed its key line (a key login is refused), deleted the key pair and all uploaded folders; the owner removed the sudoers rule, the runner, `/usr/local/share/fv2-board` and `/var/lib/fv2-board` (owner confirmation, not read back by the agent; receipts archived first). At the owner's request old board data from earlier sessions was archived (1169 files, hash-verified) to `E:/Codex/board-archive-20261211` and deleted from the board.

## Runner hardening after the INT07/SDK07 review (2026-12-12)

The runner now creates `/run/fv2-board` with mode `0700` to address delta review 2 finding L8. It checks that the directory is root-owned and has exactly that mode, and refuses directory symlinks. It opens `/run/fv2-board/lock` with `O_NOFOLLOW` and requires a regular file. A held lock still reports "board is busy" (exit 2, no receipt, PL untouched). Lock open failures also return exit 2. The root-only bitstream copy directory is a named constant. POSIX unit tests cover lock directory creation and validation, lock contention, a linked lock, lock release and the run deadline (exit 1, SoC held in reset). Three mutants of the earlier runner were caught (`k5-runner-mutations-20261212`).

On the host, every value placed in a remote command passes an allow-list (remote folders must match `/home/xilinx/fv2_run_` plus 8 alphanumerics). The host computes the expected runner hash from `packages/fault-sdk/v2_board_run.py`, and a unit test checks that it is in release-check's `REVIEWED_RUNNERS`. The new runner SHA-256 is `0bb81f549d14900cf035d468d11e6aa7be08381c4500f82aa0b16fa3d6526e28`. A future board session requires the owner to install this revision. The historical contention control uses the old `/run/lock` path as the board user. To repeat that control with this revision, the owner must arrange for a root process to hold the new lock.

## Fourth session (2026-12-13)

The owner approved board runs again (實版也可以) and installed the hardened runner (sha256 0bb81f54…), the K4_75 bitstream/HWH (c7637854…, c3b4206e…, matching the target manifest) and the single sudo rule with `owner_run.sh` (scripts, checksums and the public key kept in `evidence/k9-v2-board-install-20261213`); the agent used a new key (faultv-board-20261213) and the pinned host key. Before running, the agent read back the installed hashes and the sudo rule. Runs: the 16 standard cases plus the guarded FaultOS sequencer HAL (`os_seq`, OS03) in `k7-v2-board-20261213T132314Z-d81702d1`. The 16 standard cases passed; `os_seq` returned the 35 expected words in both boots but failed a `PROGRAM_STATUS == 1` rule copied from the marker firmwares (this firmware never writes it). After fixing that expectation, `os_seq` passed alone (`k7-v2-board-20261213T132744Z-404e3776`); both runs are kept. Offline re-audit: `k7-v2-board-reaudit-20261213T132923Z-82c887cc` (the earlier `…132852Z-c1bf2cf2` had an ineffective control and is kept).

Closure: the agent deleted its key pair in WSL and tried to remove its key line from the board; its read-back did not print, so the owner's `owner_revoke.sh` re-checks and removes any `faultv-board` line, archives `/var/lib/fv2-board` to `E:/Codex/board-archive-20261213`, and removes the sudo rule, runner, bitstream copy and receipt folder.

The owner ran the revoke script and confirmed it on 2026-12-13 (not read back by the agent, which no longer has a key). The receipt archive (18 JSONL files, all identical to the committed evidence) is at `E:/Codex/board-archive-20261213` (`k9-v2-board-cleanup-20261213`).

## REL01 opt-in release profile (2026-12-17)

After the archived checks, explicit `--board` runs all 17 cases from the clean checkout and adds the fresh ID to the pinned offline audit. The profile preserves both child directories and receipt hashes. The owner installs and revokes the reviewed runner and session key per [RUNBOOK](../RUNBOOK.md). The host checks the runner before uploading and attempts cleanup even on failure. Only offline tests have run. REL01 stays PARTIAL.
