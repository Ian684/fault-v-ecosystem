# ADR 0025: activate the 2.0 target fv2-pynq-k4_75

Status: Accepted (2026-12-10). The owner chose "Activate it" in the session.

## Context

Spec §144 and ADR 0023 allow the switch from `APPROVED_STAGED` to `ACTIVE` once SDK, CC, Sim, OS, NN, Debug and Lab pass on the target and board receipts for the ported paths exist. Both conditions now hold:

- 2.0 RTL: SDK `k7-v2-sdk-20261210T100039Z-d0888f1b`, NN/CC `k7-v2-nn-20261210T102409Z-03684fef`, OS `k7-v2-os-20261210T101504Z-d1e484bb`, Debug `k7-v2-debug-20261210T101850Z-915cbc92`, Lab mutations `k7-v2-mutations-20261210T103218Z-09f35889`.
- Board (ADR 0024): `k7-v2-board-20261210T114342Z-2d1e9a06` passed 16/16 cases with two boots each. Its audit rejects 7 tampered controls (`k7-v2-board-audit-controls-20261210T114717Z-3753a6bf`).

## Decision

1. `contracts/target.lock.json` marks `fv2-pynq-k4_75` as `ACTIVE`. The manifest bytes, contract hash and hardware commit are unchanged.
2. An `ACTIVE` entry must carry `activation` with this ADR, a board receipt and the RTL receipts. `fv` re-verifies on every use that each named receipt exists, passed (`exit` 0) and names this target's contract hash and hardware commit. A missing, failed or foreign receipt makes the lock invalid.
3. `fv v2 build|compile|sim|debug` no longer need `--allow-staged-target` for this target. The flag remains for any future 2.0 target that is still staged, and that refusal is unit-tested.
4. Not adopted on this target, as before: certified/class-only output (PARAMS SEQ_CERT=0), B7 (`fv2_b7.c` not bound), joint/adaptive policies, and the v1 DMA/DOT4 job HAL. These stay refused.
5. The v1 targets and `load_profile` are unchanged.

## Evidence after activation

| Check | Receipt |
| --- | --- |
| Second board session under ACTIVE, labelled BOARD_MEASURED (the first used a non-index label and is kept) | `k7-v2-board-20261210T115444Z-447ef5c5` |
| Debug without the flag | `k7-v2-debug-20261210T115423Z-362cd237` |
| Studio panel ACTIVE with board column, flag-free 2.0 jobs (Chromium) | `k6-studio-v2-20261210T115830Z-affa4532` |
| Claim index with V2-BOARD | `k5-evidence-index-20261210T115822Z-99b73320` |
