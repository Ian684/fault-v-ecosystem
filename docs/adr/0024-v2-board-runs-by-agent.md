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

- Until the owner installs the runner and the sudoers rule, `sudo -n` on the board fails and no 2.0 board run happens; rows that need the board stay PARTIAL.
- Activation (`ACTIVE`) still needs its own ADR after the board receipts pass audit.
