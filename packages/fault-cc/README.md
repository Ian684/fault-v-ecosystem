# fault-cc

FaultCC imports ONNX default-domain opset 13 integer classifier graphs. The current input is signed INT8 `[1, features]`. It supports constant signed INT8 MatMulInteger weights with default zero points, INT32 Add with a constant broadcast bias, and ArgMax along the feature axis with first-index ties. The importer rejects dynamic, oversized, external or structurally unsupported data. It proves the INT32 bound before lowering an addition. [MatMulInteger](https://onnx.ai/onnx/operators/onnx__MatMulInteger.html) · [Add](https://onnx.ai/onnx/operators/onnx__Add.html) · [ArgMax](https://onnx.ai/onnx/operators/onnx__ArgMax.html)

`inspect` prints the typed IR with its source and target identities. `lower` generates a freestanding C entry point using FaultNN, removes operations unreachable from graph outputs, and enforces a provisional 512-byte limit for intermediate tensor arrays. The entry point returns outputs in ONNX graph order as flattened INT64 values. The v1 runner builds and packages the generated C and checks it with FaultSim and pinned ASIC RTL against ONNX's reference evaluator. The current integration covers output heads. Full Conv1D networks and lifetime allocation are later acceptance work.

```sh
python -m pip install -r packages/fault-cc/requirements.txt
python -B fv.py cc inspect model.onnx --target fv1-asic-core
python -B fv.py cc lower model.onnx --target fv1-asic-core --output model.c
```
