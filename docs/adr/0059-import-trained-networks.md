# ADR 0059: import networks as they are trained

Date: 2026-12-23. Status: accepted.

## 給 owner 的中文摘要

- 以前只能編譯本專案自己格式的模型。現在 `fv cc import` 直接讀 PyTorch 匯出的 ONNX，浮點或 QDQ（已量化）都可以。
- 硬體跑不了的模型會被拒絕，並說明原因。能跑的模型會附報告：哪些改動完全不影響答案、哪些有四捨五入，以及和原檔相比有多少判斷不同。
- 匯入後的模型可以直接編譯到 2.0，並用 `fv v2 prove` 證明硬體算的就是這個模型。

## Decision

1. `packages/fault-cc/trained_onnx.py` follows the input through the ONNX graph and accepts one to four Conv1D layers with ReLU and a head of two fully connected layers, on all frames or on their mean. Any other graph is refused with the reason.
2. The steps are of two kinds. Exact ones only change the form: batch normalization inside the layer, zeros up to a multiple of four, the order of the features. The others round. The report lists the first kind and measures the second: the file itself, run by ONNX's reference implementation, against the INT8 network on the same windows.
3. A QDQ file keeps its own integers and scales. For a floating-point file, every second example window sets the ranges and the others measure the result, so no window does both.
4. The result is the native format of ADR 0012, now with one to four Conv1D layers. The 1.0 backends still need three.
5. FaultCC does not train. Better accuracy comes from training with quantization and importing the QDQ file.

## How it is checked

- `tests/test_trained_onnx.py`: small graphs made in the test, refusals included.
- `tests/fuzz_trained_onnx.py`: random PyTorch networks, exported in four ONNX versions and quantized by ONNX Runtime in three ways. The answers taken for the file must equal ONNX Runtime, the network that was read must equal PyTorch before rounding, and the measured INT8 network must equal `fault-nn/stream_v2.py`. 480 networks pass (seeds 7 to 14). They found one fault: ONNX's reference implementation has no QuantizeLinear for files before version 19.
- `tests/check_trained_networks.py`: four networks that the hardware project trained on real recordings, on tune windows.

| Network | File | Same class as the file | Correct, file -> INT8 |
|---|---|---:|---:|
| CWRU bearings, 10 classes | floating point | 289 of 300 | 275 -> 272 |
| | QDQ | 600 of 600 | 507 -> 507 |
| Paderborn, all frames | floating point | 296 of 300 | 138 -> 138 |
| | QDQ | 600 of 600 | 290 -> 290 |
| Paderborn, mean of the frames | floating point | 298 of 300 | 125 -> 123 |
| | QDQ | 579 of 600 | 262 -> 261 |
| Speech commands | floating point | 270 of 300 | 201 -> 194 |
| | QDQ | 599 of 600 | 396 -> 395 |

The Paderborn networks are weak on bearings they have not seen, in floating point too. The table shows what the import changes, not how good a network is.

## Example

`examples/bearing-alarm` has a network that is trained in seconds on synthetic vibration, so its files can be shared. It goes from PyTorch to a 2.0 image that is proven for every input:

```sh
python -B fv.py cc import examples/bearing-alarm/network.onnx --data examples/bearing-alarm/windows.npz --output network.json
python -B fv.py v2 compile network.json --hop 256 --variant state --output-dir build/alarm --target fv2-pynq-k4_75
python -B fv.py v2 prove build/alarm network.json --target fv2-pynq-k4_75
```
