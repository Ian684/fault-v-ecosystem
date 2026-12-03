# fault-cc

FaultCC imports ONNX default-domain opset 13 integer classifier graphs. The current input is signed INT8 `[1, features]`. It supports constant signed INT8 MatMulInteger weights with default zero points, INT32 Add with a constant broadcast bias, and ArgMax along the feature axis with first-index ties. The importer rejects dynamic, oversized, external or structurally unsupported data. It proves the INT32 bound before lowering an addition. [MatMulInteger](https://onnx.ai/onnx/operators/onnx__MatMulInteger.html) · [Add](https://onnx.ai/onnx/operators/onnx__Add.html) · [ArgMax](https://onnx.ai/onnx/operators/onnx__ArgMax.html)

`inspect` prints the typed IR with its source and target identities. `lower` generates a freestanding C entry point using FaultNN, removes operations unreachable from graph outputs, and reports a checked workspace with a 512-byte limit for intermediate tensor arrays. It places only disjoint tensor lifetimes in the same storage. Use `--storage sequential` to reproduce the comparison and `--storage reuse` for the default layout. The entry point returns outputs in ONNX graph order as flattened INT64 values. Full Conv1D networks remain later acceptance work.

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
