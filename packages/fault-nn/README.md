# fault-nn

Include `fault_nn.h` and build `fault_nn.c` with a C11 compiler. The scalar API is freestanding and uses caller-owned storage.

| Operation | Supported scalar input and output |
| --- | --- |
| Dot, dense and MatMul | Symmetric signed INT8, signed INT32 bias, widen then saturate to INT32. Dense and fixed-shape batched MatMul requantize to INT8. |
| Add, subtract, clamp and ReLU | Contiguous signed INT8 or INT32. Add and subtract saturate at the declared width. ReLU uses clamp bounds 0 and the type maximum. |
| Conv1D | Contiguous time-major INT8, fixed channels and taps, valid or left-causal padding, positive stride and unit dilation. |
| Max and average pool | Contiguous signed INT8, valid windows and positive stride. Average rounds ties away from zero. |
| Requantize and argmax | RQNT8 signed multiplier, shift 0–31 and signed output zero point. INT8 and INT32 argmax return the first maximum. |
| Streaming causal Conv1D | One frame per call, stride one, caller provides taps × channels bytes for the ring. Initialize to reset its history. |

Provide a full output buffer of the documented shape. Mutable output must be disjoint from input, weights, bias and state. INT32 objects and index outputs require native alignment. A rejected call leaves output and stream state unchanged. The stream API consumes successive frames without interpreting time stamps. Callers reset it after a discontinuity.

`fv_nn_tensor_dot_rows` accepts borrowed signed INT8 rows with independent positive byte strides, including transposed and padded layouts. Each input declares its accessible byte length, zero point and memory region. The function computes the sum of centered products and bias in INT64, saturates to INT32, and writes one output per row. The workspace declares a byte capacity, writable region and nonzero owner ID. The caller assigns the region and owner and keeps the input and workspace live throughout the call. This API validates those descriptors and rejects writes into a read-only region, mismatched owners and overlap. It does not provide memory protection.

The host verifier uses a Python integer reference and UBSan. The RV32I integration example runs through FaultSim and Fault-V 1.0 ASIC RTL with the testbench UART divisor set to 16. Its arithmetic uses the RV32I compiler runtime and does not depend on the M extension. The example measures no board or application latency.

The full-model verification uses the public Conv1D, clamp, dense, dot and INT32 argmax kernels on the frozen speech and bearing flat models. It independently checks the final convolution frames, hidden activation, all logits and the predicted class. The inputs are saved tune windows. [Full-model evidence](../../evidence/k3-cc-native-20261207T114719Z-8d8de9c9/receipt.json)

On the pinned v1 ASIC, `FAULT_NN_V1_PACKED` enables inline DOT4 and RQNT8 in the same kernel source. Inputs can start at any byte alignment. The implementation packs full groups of four in the kernel, then accumulates remaining lanes in scalar code. The measured report covers three shapes each for dot, dense and Conv1D. The planner uses exact matches and returns scalar with unknown latency for unmeasured shapes or target identities. Selection applies to the compilation unit. The cycle counts describe the benchmark input and marker interval.

`fault_nn_v1.h` has the fastest kernel for the v1 ASIC. `fv_nn_v1_filters` computes a dense layer, or one frame of a convolution, with one job of the DOT4 streaming engine per filter; the CPU finishes a filter while the engine sums the next one. The results equal those of `fault_nn.c` bit for bit. The caller owns the engine during the call. Operands that are not word-aligned in SRAM, and jobs that the engine refuses, run on the CPU. `fv cc compile --backend engine` uses it. [ADR 0054](../../docs/adr/0054-engine-backend-and-clocked-faultsim.md)

On the v1 ASIC, include `fault_nn_dma.h` with the SDK job HAL to stage a dot input from application DMEM into scratch SRAM. The source, destination and length must be word-aligned. Callers hold exclusive ownership of the DMA engine and buffers, including while draining a timed-out transfer. The planner exposes eligible length and scratch requirements. Automatic selection remains scalar or packed until a comparable DMA benchmark supports a decision.

```sh
python3 -B tests/run_nn_scalar.py
python -B tests/run_nn_v1.py --hardware ../Fault_V2_Diamond/fault-v --vivado D:/Xilinx/Vivado/2022.2/bin
python -B tests/run_nn_bench.py --hardware ../Fault_V2_Diamond/fault-v --vivado D:/Xilinx/Vivado/2022.2/bin
python -B fv.py nn select --target fv1-asic-core --operator dot --shape 16 --evidence evidence/k2-nn-bench-20261203T113416Z-fad63f61/receipt.json
```
