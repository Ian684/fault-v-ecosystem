# ADR 0028 · Depthwise Conv1D in v1 canonical ONNX

Accepted 2026-12-13 for O05. The public full-model compiler imports
`native_onnx` and uses `native.lower_external` through `deploy`. Keep the
separate integer head importer and the firmware ABI unchanged.

Within ADR 0018's opset 13 graph, a causal layer may now have
`group = input channels = output channels`, weights [C,1,K], one stride S
and pads [K-S,0]. The existing limits are C,K ≤ 64 and 1 ≤ S ≤ K.
Use either signed ConvInteger or Cast both INT8 operands to FLOAT, Conv,
then Cast to INT32 before adding the bias. For layer conv1 the cast outputs
are conv1_x32, conv1_w32 and conv1_i32. The exact node names, attributes,
constants and wiring must round trip. See the [packed example](../../evidence/o05-depthwise-20261213T125723Z-c7e262f2/1-model.onnx).
Other group layouts, dilation attributes, auto_pad and noncanonical casts
are rejected. Conv2D and arbitrary floating point networks remain outside scope.

The absolute sum of products is bounded by 64 × 128², so binary32 can
represent all intermediate integer sums exactly. Expand filters along the
channel diagonal before checking accumulators and allocating weights.
This costs C²K bytes for the weights. The existing SRAM and DMEM checks
charge that full cost. No sparse storage or performance benefit is claimed.

NumPy uses compact filters on padded NCL windows. An identity head with
known INT32 offsets exposes every final INT8 activation in the UART logits.
Seeds 0–2 cover positive half ties, clipping at 127 and ReLU. Seed 1 also
runs twice on pinned RTL. The regression compares all four .fvp hashes with
the [pre-change receipt](../../evidence/k3-cc-applied-kernels-20261210T040055Z-01714da7/receipt.json)
and checks generated C, GPIO bytes and memory plans.

Reproduce in the FaultCC environment with Ubuntu-D and the archived tune
windows. Set FV_O05_SAMPLES to the same samples directory for unittest discovery.

```powershell
python -B tests/run_cc_depthwise.py --samples E:/Codex/fault-v-ecosystem/.tooling/k3-cc-native-20261204T094530Z-81baa670 --hardware E:/Codex/Fault_V2_Diamond/fault-v --verilator-wsl Ubuntu-D
```

The [initial run](../../evidence/o05-depthwise-20261213T125541Z-a049daea/receipt.json)
used test files with a trailing CRLF. The [repeat](../../evidence/o05-depthwise-20261213T125723Z-c7e262f2/receipt.json)
binds the LF files and added rejection tests.
