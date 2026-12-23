# ADR 0058: both 2.0 targets on the fixed firmware

Date: 2026-12-23. Status: decided by the owner in chat (「換新韌體重驗」). The targets are `APPROVED_STAGED` until their RTL and board runs have passed on the new pin.

## 給 owner 的中文摘要

- 舊韌體用 32 位元數取樣。同一個串流跑滿 2^32 個取樣（16 kHz 約 74 小時）後，`fast_gap` 版本會無聲地給錯類別。硬體端把它判為 High，規格 16.3 不允許帶著它結案。
- 硬體端已修好（`adf656b`），你在那邊核准了兩份新的目標檔。這裡把兩個目標都換過去，並把 2.0 的模擬和上板全部重跑。
- 晶片設計、位元檔、指令集都沒變。我們的模型裡，只有 `fast_gap` 的映像檔跟著改變。

## Decision

1. `contracts/target.lock.json` pins the manifests of hardware commit `ea5d701`. Both name `adf656b` as their hardware commit. The owner approved them in the hardware project on 2026-12-23 (hardware ADR-0038).

   | Target | Manifest before | Manifest now |
   |---|---|---|
   | `fv2-pynq-k4_75` (default) | `a77f2a9a…`, hardware `f7272017` | `1c6eeb44…` |
   | `fv2-pynq-h2t-k4_62` | `52f4c761…`, hardware `80e8693` | `bb8c0138…` |

2. Three bound files change. RTL, bitstreams, instruction set and memory map do not.

   | File | Change | Effect here |
   |---|---|---|
   | `fv2_main.c` | the sample counter is right for every model shape | `fast_gap` images change; all others stay byte-identical |
   | `fv2c.py` (K4_75 only) | refuses models the sequencer cannot run | none: `lower_v2.py` already refused them |
   | `abi_v1.md` (K4_75 only) | one clarifying sentence | none |

3. Both targets now bind the same compiler and firmware. `packages/fault-cc/v2_bound` holds the only copy and `v2_bound_h2t` is gone.
4. `image.json` no longer has `restart_before_samples`: no accepted model needs a restart. This replaces the limit described in ADR 0050.
5. All receipts of the old pin stay in `evidence/`. In the acceptance ledger, new runs replace those that name the old contract.

## How the fix is checked

- **RTL and board:** every 2.0 test of this project runs again on both targets. None of these streams comes near 2^32 samples, so they show that nothing else broke, not that the counter is right.
- **The counter itself:** `tests/fuzz_v2_bound.py` starts the real firmware in FaultSim shortly before the counter goes back and compares every hop with the independent reference. Six model shapes must stay exact. Three runs with the lines from before the fix must fail, two of them without an error message and one with `BADCMD`.
- **On the board:** the hardware project ran the fixed firmware on the same PYNQ-Z2, once past 2^32 samples (its receipt `EV-FW2-BOARD`). That is its evidence, not ours.

## What it does not show

- Our own board runs do not reach the counter limit.
- The simulated runs start near the limit instead of counting up to it.
