# ADR 0060: a clock for the 2.0 target, and the longest time for every input

Date: 2026-12-23. Status: accepted.

## 給 owner 的中文摘要

- FaultSim 現在會算 2.0 的週期。和電路（RTL）逐條指令比對，兩個 2.0 目標都沒有任何一條差一個週期。
- 新指令 `fv v2 time`：給出一個模型「不論輸入什麼、不論跑多久」每一段最多要多少時間，並回答跟不跟得上感測器。
- 為什麼不能只看模擬：韌體每段都要對樣本計數做除法，跑越久數字越大、除法越慢。短模擬會低估，隨機網路中，實際時間最多是短模擬的 1.72 倍。

## Decision

1. `packages/fault-sim/v2_timed.py` counts cycles for compiled 2.0 models. `fv v2 sim` prints them for every hop. No time depends on a data value; it depends on addresses, sizes and the way through the program.
2. `packages/fault-cc/time_v2.py` runs the program once with unknown bits in place of the input. The longer side of each open decision counts. After the first hop the state is made general until it repeats, so the bound also covers the sample counter at every value. How it works stands at the top of the file.
3. The variants `epoch` and `dense` exist for hardware tests and get no bound. The answer is then `NOT_BOUNDED` with a reason, never a guess.
4. The bound starts when the program could read its input. It does not contain the time that the host or the sensor needs to deliver it.

## How it is checked

| Check | Result |
|---|---|
| Every retirement of random networks and programs, FaultSim against the RTL (`tests/run_v2_timed.py`) | 2 targets, 492 images each, 12,320,123 instructions each: every cycle equal; all 11 planted errors noticed |
| Recorded RTL stamps of six model cases (`tests/test_v2_timed.py`) | every hop equal |
| Bound against measured times of random networks, also with the sample counter near its end (`tests/fuzz_time_v2.py`) | 95 images of 61 networks, 760 runs, 7,144 hops: never exceeded; the bound is 1.09 times the longest run in the median, 1.38 times at most |
| Random programs: every register and memory word is a value that the analysis allows (same script) | 4,000 programs, 48,000 runs: none outside |
| Errors planted in the analysis (same script) | all 12 shown |
| PYNQ-Z2 record of 2026-12-23, the network that keeps the host waiting (`pu3_gap`, two boots) | longest hop 72,583 cycles, as on the RTL; bound 76,897 |

Recorded networks on `fv2-pynq-k4_75` (76.9 MHz), cycles for a hop:

| Network | Hop | RTL run | Bound | Bound in ms |
|---|---:|---:|---:|---:|
| Paderborn, all frames | 64 | 7,540 | 11,194 | 0.146 |
| Paderborn, mean of the frames | 64 | 72,583 | 76,897 | 1.000 |
| the same, `fast_gap` | 64 | 27,667 | 27,709 | 0.360 |
| Speech commands, all frames | 512 | 38,785 | 42,139 | 0.548 |
| Speech commands, mean of the frames, `fast_gap` | 512 | 58,894 | 58,960 | 0.766 |

The bearing alarm of `examples/` needs at most 15,712 cycles (0.204 ms) for a hop of 16 ms.

## Limits

- The bound rests on the clock of `v2_timed.py`. The RTL comparison covers the instructions and commands that compiled models use.
- Networks whose hop and input ring come back to the same place only after hundreds of hops take minutes to analyse. A hop that divides the window keeps this short.
- On the board, an interval between two answers contains the time that the program waits for the host. Only a network that is slower than its host shows its own time there.
