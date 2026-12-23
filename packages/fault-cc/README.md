# fault-cc

FaultCC imports ONNX default-domain opset 13 integer classifier graphs. The current input is signed INT8 `[1, features]`. It supports constant signed INT8 MatMulInteger weights with default zero points, INT32 Add with a constant broadcast bias, and ArgMax along the feature axis with first-index ties. The importer rejects dynamic, oversized, external or structurally unsupported data. It proves the INT32 bound before lowering an addition. [MatMulInteger](https://onnx.ai/onnx/operators/onnx__MatMulInteger.html) · [Add](https://onnx.ai/onnx/operators/onnx__Add.html) · [ArgMax](https://onnx.ai/onnx/operators/onnx__ArgMax.html)

`inspect` prints the typed IR with its source and target identities. `lower` generates a freestanding C entry point using FaultNN, removes operations unreachable from graph outputs, and reports a checked workspace with a 512-byte limit for intermediate tensor arrays. It places only disjoint tensor lifetimes in the same storage. Use `--storage sequential` to reproduce the comparison and `--storage reuse` for the default layout. The entry point returns outputs in ONNX graph order as flattened INT64 values. Full Conv1D networks use the `native` and `native-onnx` formats below.

`QLinearMatMul` accepts signed INT8 features and constant weights, scalar zero points of zero and power-of-two scalar scales whose combined multiplier is `2^-shift` for `shift` from 0 through 24. The generated C rounds half values to evens and clamps to signed INT8. Its output can feed either supported matmul form or ArgMax. [ONNX operator](https://onnx.ai/onnx/operators/onnx__QLinearMatMul.html#qlinearmatmul-10) · [Operator verification](../../evidence/k3-cc-quant-20261204T092326Z-ff56075f/receipt.json) · [v1 target verification](../../evidence/k3-cc-v1-20261204T092333Z-cbf284e1/receipt.json)

| Graph | Temporary bytes, sequential → reuse | Deepest RTL stack store, bytes | RTL cycles for input 1, sequential → reuse |
| --- | ---: | ---: | ---: |
| Speech output head | 84 → 80 | 336 → 320 | 140,682 → 140,682 |
| Speech head with split bias | 204 → 80 | 448 → 320 | 142,602 → 142,602 |
| Paderborn head with split bias | 64 → 24 | 240 → 208 | 32,031 → 31,966 |

The v1 runner builds each graph through the SDK and verifies both layouts in FaultSim and twice-booted ASIC RTL against identical ONNX reference outputs. The split-bias graphs use the frozen output weights and split the original bias into four exact integer adds. These measurements cover the output heads. [Matched RTL and memory audit](../../evidence/k3-cc-storage-20261203T134602Z-a48afbe9/receipt.json)

```sh
python -m pip install -r packages/fault-cc/requirements.txt
python -B fv.py cc inspect model.onnx --target fv1-asic-core
python -B fv.py cc lower model.onnx --target fv1-asic-core --output model.c
```

Native frozen exports use `--format native`. The generated `fv_native_run` consumes a cold raw INT8 stream and returns INT32 logits and the first-max class at the last stride-aligned window. Pass a count of at least `input_window` divisible by `stride`, an INT8 scratch buffer of at least `lowering.workspace_bytes`, a logits buffer sized to the number of classes, and a writable class index. Input, scratch and output buffers must occupy disjoint storage. The lowering manifest records the scratch and parameter bytes. The SDK link still validates the complete IMEM and DMEM layout including the application's input and initialized data.

```sh
python -B fv.py cc inspect model.json --format native --target fv1-asic-core
python -B fv.py cc lower model.json --format native --target fv1-asic-core --output native_model.c
```

The native C host harness verifies the four frozen speech and bearing networks through the CLI with tune inputs and the pinned reference oracle. [Native lowering and evidence](../../docs/adr/0012-native-causal-conv1d-lowering.md)

Native lowering reports ring offsets and sizes plus minimum target memory. Use `--enforce-target-memory` to reject an over-capacity target before writing C. The report accounts for scratch rings, staged weights where applicable, parameters, output words and the SDK stack reservation. The final SDK link checks alignment, application data and executable size.

## Networks trained in PyTorch

`fv cc import` reads the ONNX file that PyTorch or ONNX Runtime writes, in floating point or with QuantizeLinear/DequantizeLinear pairs (QDQ), and writes the INT8 network for `fv v2 compile`:

```sh
python -B fv.py cc import network.onnx --data windows.npz --classes good,worn --output network.json
```

It accepts one to four Conv1D layers with ReLU and a head of two fully connected layers, on all frames or on their mean. Batch normalization, groups, dilation and ReLU6 are fine. The first stride must be a multiple of 4, and padding is only possible before the window: in a stream, the next samples come after it. Everything else is refused with the reason.

`--data` holds windows (`.npy`, or `.npz` with `x` and, if known, the class numbers `y`). A floating-point file needs it: half of the windows set the ranges, the other half measures the result. The report says how many classes differ from the original file, how far the logits are apart, and which changes cannot alter an answer. A QDQ file keeps its own integers. If too many classes change, train with quantization and import the QDQ file. [ADR 0059](../../docs/adr/0059-import-trained-networks.md)

## Exact causal ONNX

Export a frozen native causal Conv1D network to standard ONNX opset 13, then import or lower the validated graph through FaultCC.

```sh
python -B fv.py cc export-onnx model.json --output model.onnx
python -B fv.py cc inspect model.onnx --format native-onnx --target fv1-asic-core
python -B fv.py cc lower model.onnx --format native-onnx --target fv1-asic-core --output model.c
```

This path covers a fixed-window, three-layer causal INT8 graph with flat or sum-pooling heads. The graph expresses stride-aware padding, exact fixed-point requantization and stable first-index argmax using standard ONNX operators. The importer checks the fixed input shape and bounds initializer type, rank and size before decoding. It rejects external data and duplicate entries, reconstructs the parameters and verifies the complete graph against its canonical equivalent. The `onnx` format handles the separate integer classification-head subset. [Scenario B evidence](../../docs/acceptance/K8_REPORT.md)

For integer classification graphs, pass `--keep-dead-nodes` to `fv cc lower` to disable dead-node elimination. The lowering manifest records the pass setting and the number of removed nodes. The usual intermediate stack budget applies in either mode.

Use `--fold-zero-bias` to remove internal INT32 additions with constant all-zero bias. Named graph outputs and nonzero biases keep their original operations. The pass defaults to off and its removal count appears in the lowering manifest.

Deploy one canonical Conv1D ONNX network with the v1 simulator's GPIO lab harness:

```text
python fv.py cc compile model.onnx --target fv1-asic-core --mode full --input window.int8 --out build
python fv.py cc explain build/firmware.fvp --target fv1-asic-core
```

The input is one exact window of raw signed INT8 bytes in model order. Use a new output directory. The SDK writes `firmware.fvp`, the UART boot frame `uart.bin`, and `gpio-input.bin` containing parameters followed by the window. The running firmware validates both CRCs and sends signed little-endian INT32 logits, a class byte and an `N` terminal marker over UART. `deployment.json` records the input identity, IR, kernel decisions, memory plan, linker segments and artifact hashes. The explain command checks the target, package identity and companion files before returning that manifest. The v1 deployment command accepts the full mode for the pinned ASIC target.

Use `--backend packed` to request the v1 DOT4 and RQNT8 backend. The compiler checks those two ISA capabilities before building and records that the backend was explicitly requested. The default remains the scalar fallback when no cost evidence is supplied.

Use `--backend engine` for the fastest code: every filter is one job of the DOT4 streaming engine. On the pinned RTL the speech network needs 8.1 million cycles for a window of 0.512 s, input included. That is 0.325 s at 25 MHz; `packed` needs 5.2 s. The network owns the engine while it runs, and its ring buffers need more scratch memory. [ADR 0054](../../docs/adr/0054-engine-backend-and-clocked-faultsim.md)

`cc run` runs a compiled package on FaultSim with a clock. It prints the logits, the class, the cycles of the window and the cycles of each function:

```text
python fv.py cc run build/firmware.fvp --target fv1-asic-core
```

## Fault-V 2.0

`fv v2 compile` takes the same ONNX or native network and writes an image for the 2.0 sequencer: `model.json`, `fv2_model.h`, `load.hex` and `image.json`. The lowering and the streaming firmware are the hardware project's own files, vendored byte for byte in `v2_bound` and bound by the locked manifests of both targets: do not edit them. Variants are `state`, `fast_gap`, `epoch` and `dense`; certified heads and software state are refused because the locked target does not provide them.

```sh
python -B fv.py v2 compile model.onnx --hop 64 --variant state --output-dir build/v2 --target fv2-pynq-k4_75
```

`fv v2 sim build/v2 --input samples.hex` runs the image in FaultSim: the bound firmware instruction by instruction, with the sequencer. It prints the output words, the logits, class and cycles of every hop, and a sequencer error if there was one. The words are the same as in RTL (`tests/run_v2_nn.py`) and on the board (`fv v2 board-prepare`), and the cycles are those of the RTL (`tests/run_v2_timed.py`). [Module port](../../docs/adr/0023-v2-module-port.md)

A stream may run for ever: the bound firmware counts its samples in 32 bits, but its answers stay exact when that counter goes back (`tests/fuzz_v2_bound.py`). [ADR 0058](../../docs/adr/0058-repin-fixed-firmware.md)

### Proof for every input

`fv v2 prove` takes the image and the model and proves that the image computes the model for **every** input stream of the given length, not only for tested ones.

```sh
python -B fv.py v2 prove build/v2 model.onnx --target fv2-pynq-k4_75 --counterexample wrong.hex
```

| Result | Meaning | Exit code |
|---|---|---|
| `PROVEN` | every output word equals the reference for all 2^(8 * samples) streams, no sequencer error, no weight changes | 0 |
| `DIFFERS` | the image is wrong; `counterexample` shows a hop, and the file holds input words for `fv v2 sim` that show it | 1 |
| `NOT_PROVEN` | the proof met something without an exact rule, or a difference that no stream showed; says nothing about the image | 1 |

Without `--hops` the stream is long enough that every ring buffer was filled from each of its places. The proof does not cover longer streams. It trusts the CPU and sequencer models of FaultSim, the reference `fault-nn/stream_v2.py` and the prover itself, not the compiler or the firmware. How it works: `prove_v2.py`, `proof_terms.py`. [ADR 0051](../../docs/adr/0051-proof-for-every-input.md)

### Always in time

`fv v2 time` gives the longest time that a hop can take, for every input and however long the program runs, and compares it with the sensor.

```sh
python -B fv.py v2 time build/v2 model.onnx --target fv2-pynq-k4_75 --sample-rate 16000
```

A simulation is not enough for this. The firmware divides its sample counter, which takes longer as the counter grows, so a short simulation shows less than the longest time. The answer is `BOUNDED` with the times, or `NOT_BOUNDED` with the reason; the exit code is 0 only if the image is bounded and in time. The time that the program waits for its input is not part of it. How it works: `time_v2.py`. [ADR 0060](../../docs/adr/0060-time-bound.md)

### All of it in one command

`fv v2 check` imports a trained network, compiles it, and says whether it fits, how much its answers change, whether the image is proven and whether it is always in time. It also plays some of the example windows as one stream.

```sh
python -B fv.py v2 check examples/bearing-alarm/network.onnx --data examples/bearing-alarm/windows.npz --sample-rate 16000 --output-dir build/check --target fv2-pynq-k4_75
```

The exit code is 0 only if the answer to every question is yes. `python -B tests/run_flow_board.py build/check` runs the same image on the board during an open board session. FaultStudio shows all of this on the page `flow.html`.

## Random models

`tests/fuzz_compiler.py` compiles random classifier graphs and random Conv1D networks, for the engine backend too, and compares every output with references that share no code with the compiler. It also puts known faults into the generated C and fails unless each one is caught. `tests/fuzz_v2_bound.py` does the same for `fv v2 compile`: random networks in every variant, faults in copies of the bound compiler and firmware, and streams across 2^32 samples. `tests/fuzz_time_v2.py` looks for a hop that takes longer than `fv v2 time` says.
