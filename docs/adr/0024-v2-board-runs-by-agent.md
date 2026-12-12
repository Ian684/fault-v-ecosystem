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

The review's low items are fixed in the source; the board still has none of it installed (access was removed on 2026-12-11). The lock is opened with `O_NOFOLLOW`, must be a regular file, and a held lock is refused with "board is busy" (exit 2, no receipt, PL untouched). The root-only bitstream copy directory is a named constant. POSIX unit tests now cover lock contention, a linked lock, lock release and the run deadline (exit 1, SoC held in reset); three mutants of the runner are each caught (`k5-runner-mutations-20261212`). A unit test requires the runner source to hash to a revision in release-check's `REVIEWED_RUNNERS`, so an unreviewed edit cannot silently become the expected hash. Known limit (delta review 2, L8): `/run/lock` is world-writable, so the board's normal user can hold or pre-create the lock; both cases fail closed (exit 2). A root-only lock directory is left for the next runner revision. On the host, every value placed in a remote command passes an allow-list (remote folders must match `/home/xilinx/fv2_run_` plus 8 alphanumerics), and the expected runner hash is computed from `packages/fault-sdk/v2_board_run.py` instead of being typed in. New runner sha256: `f4f2d16b969fd740731032d968306434ac8bf49b7063131fd83706ac71d47f64`. The next board session needs the owner to install this revision; the controls script expects the new busy message unless the installed runner is 3c6af13f.
