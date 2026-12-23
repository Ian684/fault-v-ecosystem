# ADR 0058: both 2.0 targets on the fixed firmware

Date: 2026-12-23. Status: decided by the owner in chat (「換新韌體重驗」). Both targets are ACTIVE again since the evening of the same day; the runs are listed under Activation.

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

## Activation

The lock names these runs with their hashes. All pass on the new pin.

| | `fv2-pynq-k4_75` | `fv2-pynq-h2t-k4_62` |
|---|---|---|
| SDK on the RTL | `k7-v2-sdk-20261223T095341Z-f649e074` | `k7-v2-sdk-20261223T095357Z-6ff0559d` |
| 12 model cases on the RTL | `k7-v2-nn-20261223T094515Z-ba8ad617` | `k7-v2-nn-20261223T094515Z-7e844469` |
| FaultOS on the RTL | `k7-v2-os-20261223T095430Z-5d1b9a5d` | `k7-v2-os-20261223T095518Z-0b50d4f3` |
| Sequencer HAL on the RTL | `k7-v2-os-seq-20261223T095941Z-19c6d84e` | `k7-v2-os-seq-20261223T100026Z-ac314704` |
| Debug | `k7-v2-debug-20261223T095040Z-e3cb4328` | `k7-v2-debug-20261223T095259Z-636bc276` |
| RTL mutants caught, 9 of 9 | `k7-v2-mutations-20261223T095941Z-2fa0f135` | `k7-v2-mutations-20261223T095941Z-6396e259` |
| INT04, O02 on the RTL | not on this target | `k8-v2-int04-20261223T094515Z-6a1e9df4`, `o02-board-path-20261223T095805Z-ae7b14d5` |
| PYNQ-Z2 | `k7-v2-board-20261223T105430Z-f9d0459b`, 17 of 17 | `k8-v2-h2t-board-20261223T105707Z-8e1f482d`, 20 of 20 |

The owner agreed to the board session in chat (「同意上板」) and signed in. It used the relay of ADR 0044. In the same session
the controls for reset, lock and deadline passed (`k8-v2-board-controls-20261223T110017Z-be4555f5`), and the runner refused
a changed bitstream before it programmed the chip (`k8-v2-board-bitstream-negative-20261223T110324Z-a8064509`).

## What it does not show

- Our own board runs do not reach the counter limit.
- The simulated runs start near the limit instead of counting up to it.
