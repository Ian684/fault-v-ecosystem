# fault-nn

Include `fault_nn.h` and build `fault_nn.c` with a C11 compiler. The scalar API is freestanding and uses caller-owned storage.

| Operation | Supported scalar input and output |
| --- | --- |
| Dot and dense | Symmetric signed INT8, signed INT32 bias, widen then saturate to INT32. Dense requantizes each row to INT8. |
| Add, subtract, clamp and ReLU | Contiguous signed INT8. Add and subtract saturate. ReLU uses clamp bounds 0 and 127. |
| Conv1D | Contiguous time-major INT8, fixed channels and taps, valid or left-causal padding, positive stride and unit dilation. |
| Max and average pool | Contiguous signed INT8, valid windows and positive stride. Average rounds ties away from zero. |
| Requantize and argmax | RQNT8 signed multiplier, shift 0–31 and signed output zero point. Argmax returns the first maximum. |
| Streaming causal Conv1D | One frame per call, stride one, caller provides taps × channels bytes for the ring. Initialize to reset its history. |

Provide a full output buffer of the documented shape. Mutable output must be disjoint from input, weights, bias and state. INT32 objects and index outputs require native alignment. A rejected call leaves output and stream state unchanged. The stream API consumes successive frames without interpreting time stamps. Callers reset it after a discontinuity.

The host verifier uses a Python integer reference and UBSan. The RV32I integration example runs through FaultSim and Fault-V 1.0 ASIC RTL with the testbench UART divisor set to 16. Its arithmetic uses the RV32I compiler runtime and does not depend on the M extension. The example measures no board or application latency.

```sh
python3 -B tests/run_nn_scalar.py
python -B tests/run_nn_v1.py --hardware ../Fault_V2_Diamond/fault-v --vivado D:/Xilinx/Vivado/2022.2/bin
```
