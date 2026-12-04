# K3 · FaultCC

The bounded ONNX opset 13 path matches the reference implementation on 131 requantization vectors. Directed half-value and saturation cases each completed two UART boots on ASIC v1 RTL. The native path preserves the G1 multiplier, shift and rounding rule. All four frozen networks matched the independent oracle for 11,520 values retained in convolution rings and for every checked logit and first-max class. [ONNX evidence](../../evidence/k3-cc-quant-20261204T092712Z-b18b3ceb/receipt.json) · [Native evidence](../../evidence/k3-cc-native-20261204T094530Z-81baa670/receipt.json)

The full Paderborn GAP application passed FaultSim and two RTL boots. Its matched first-boot interval was 9,733,378 cycles with the split-ring kernel and 28,923,072 with the per-tap implementation. The per-tap run timed out during its second boot. Paderborn flat hit the v1 IMEM limit. Both speech applications with a tune window embedded in the ELF hit the v1 DMEM limit. [RTL verification](../../evidence/k3-cc-native-v1-20261204T094743Z-c9345544/receipt.json) · [Timing audit](../../evidence/k3-cc-native-timing-20261204T094803Z-9e0a97ad/receipt.json) · [Capacity logs](../adr/0012-native-causal-conv1d-lowering.md)

K3 remains in progress. Expand the deployable compiler workload in the second domain and continue the required operator and planner verification.
