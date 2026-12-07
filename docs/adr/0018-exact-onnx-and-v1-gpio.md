# ADR 0018 · Exact ONNX export and v1 lab input

Accepted on 2026-12-07 for v1 simulation.

The embedded model layout exceeded DMEM for the frozen speech flat model. Keep the approved model, arithmetic and hardware contracts. Use the existing v1 GPIO input to load parameters and a tune sample and use the existing UART to return all logits. The SDK-generated ELF allocates the largest fitting parameter array in scratch alongside the ring workspace and puts remaining parameters in DMEM. Parameter and sample CRCs are checked before inference.

Use standard ONNX opset 13 for a fixed inference window. The importer accepts the supported canonical graph by regenerating it and comparing the computation and initializers. The independently executed ONNX graph and the generated firmware agree for both frozen models. A rounding mutation is rejected. This GPIO handshake is a lab testbench protocol. Board deployment needs an approved transport and a board receipt.

[Original layout failure](../../evidence/k3-cc-native-v1-20261204T123443Z-f3f8b24b/receipt.json) · [ONNX reference execution](../../evidence/k8-scenario-b-onnx-20261204T124840Z-3f7b994a/receipt.json) · [End-to-end audit](../../evidence/k8-scenario-b-audit-20261207T033622Z-0be05637/receipt.json)

Use the same testbench protocol for all four frozen flat and GAP variants. Observe architectural register x2 after firmware startup on each simulated boot. Check its minimum against the linker's reserved stack partition, independently of the static weight and ring calculations. This instrumentation resides in the ecosystem testbench. [Four-model ONNX and memory checks](../../evidence/k8-scenario-b-onnx-20261207T123622Z-da4c8ddb/receipt.json)
