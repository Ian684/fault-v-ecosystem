# K3 · FaultCC

State on 2026-12-23: all 7 required rows of K3 pass. [Acceptance matrix](ACCEPTANCE.csv). The text below was written during the work. Where it says that something is open or in progress, that was so on the day of the runs it cites.

The bounded ONNX opset 13 path matches the reference implementation on 131 requantization vectors. Directed half-value and saturation cases each completed two UART boots on ASIC v1 RTL. The native path preserves the G1 multiplier, shift and rounding rule. All four frozen networks matched the independent oracle for 11,520 values retained in convolution rings and for every checked logit and first-max class. [ONNX evidence](../../evidence/k3-cc-quant-20261204T092712Z-b18b3ceb/receipt.json) · [Native evidence](../../evidence/k3-cc-native-20261204T094530Z-81baa670/receipt.json)

The full Paderborn GAP application passed FaultSim and two RTL boots. Its matched first-boot interval was 9,733,378 cycles with the split-ring kernel and 28,923,072 with the per-tap implementation. The per-tap run timed out during its second boot. Paderborn flat hit the v1 IMEM limit. Both speech applications with a tune window embedded in the ELF hit the v1 DMEM limit. [RTL verification](../../evidence/k3-cc-native-v1-20261204T094743Z-c9345544/receipt.json) · [Timing audit](../../evidence/k3-cc-native-timing-20261204T094803Z-9e0a97ad/receipt.json) · [Capacity logs](../adr/0012-native-causal-conv1d-lowering.md)

All four frozen networks match the ONNX reference for their pinned tune input. Independently recomputed ring and weight layouts fit the v1 GPIO streaming harness in both domains. The bearing GAP deployment used 336 bytes of its 1,024-byte stack reservation on each of two fresh RTL boots. [ONNX and memory](../../evidence/k8-scenario-b-onnx-20261207T123622Z-da4c8ddb/receipt.json) · [Bearing GAP RTL](../../evidence/k3-cc-stack-rtl-20261207T123357Z-79376ef4/receipt.json)

The classifier graph's dead-node pass can be disabled. Both IR stages matched the independent ONNX interpreter on 25 vectors. Both resulting firmware packages passed FaultSim and two RTL boots each. Workspace fell from 24 to 16 bytes on the tested graph, with unchanged measured cycle intervals. [Pass verification](../../evidence/k3-cc-import-20261207T123828Z-fda5581e/receipt.json) · [Pass enabled](../../evidence/k3-cc-v1-20261207T123835Z-2d8ac8ae/receipt.json) · [Pass disabled](../../evidence/k3-cc-v1-20261207T123835Z-2ea98f4c/receipt.json)

Bearing flat also passed FaultSim and two fresh RTL boots, including rejection of a corrupt parameter payload before inference in FaultSim. Its peak was 288 bytes on both RTL boots. The linked package has 6,188 bytes of static DMEM headroom after stack reservation. [Bearing flat RTL](../../evidence/k8-scenario-b-gpio-20261207T123445Z-95329b69/receipt.json) · [Linked layout and stack audit](../../evidence/k3-cc-linked-memory-20261207T124101Z-298b74eb/receipt.json)

The public FaultCC CLI builds and explains fresh v1 SDK packages for the frozen primary speech and bearing GAP networks. Both runs verified the ONNX and sample hashes and rejected a modified UART frame, an oversized sample, an unsupported mode and an unsupported target. The build records scalar fallback for the ring dot widths without exact-shape cost measurements. [Speech CLI](../../evidence/k3-cc-deploy-cli-20261207T124750Z-326c118f/receipt.json) · [Bearing CLI](../../evidence/k3-cc-deploy-cli-20261207T124750Z-57a480ef/receipt.json)

The public Paderborn GAP package passed FaultSim and two fresh Verilator boots. All three logits and the class matched the frozen oracle. Both boots used 368 bytes of the reserved stack and reproduced the same 72,561,202-cycle marker interval. The separate packed lab build uses a different backend and package identity. [Public package RTL](../../evidence/k8-scenario-b-gpio-20261207T124347Z-8447eeda/receipt.json)

The public scalar build for primary speech exceeded the runner's 30-million-instruction FaultSim budget. The archived timeout remains part of the evidence. The CLI supports an explicit packed backend on the target with DOT4 and RQNT8. [Scalar attempt](../../evidence/k8-scenario-b-gpio-20261207T130010Z-d2b9ff8e/receipt.json)

Speech GAP completed FaultSim and two matching Verilator boots, returning all ten frozen logits and the expected class. The packed speech flat package also completed two fresh instrumented boots. The linked audit read back all four SDK packages and checked raw x2 observations against the 1,024-byte stack reservation. [Speech GAP RTL](../../evidence/k8-scenario-b-gpio-20261207T123445Z-21ff7b94/receipt.json) · [Speech flat RTL](../../evidence/k3-cc-stack-rtl-20261207T123357Z-1d3dcd6c/receipt.json) · [Linked layout audit](../../evidence/k3-cc-linked-memory-20261207T125904Z-8368b125/receipt.json)

The non-demo Paderborn GAP network was copied with a valid fourth output channel, a distinct weight column and bias. The public compiler produced a different package with no compiler edits. The independent ONNX interpreter, FaultSim and both v1 RTL boots agreed on four logits and class 3. The frozen original model remains pinned for all research results. [Changed model RTL](../../evidence/k3-cc-changed-model-20261207T132101Z-83dbff4e/receipt.json)

| Pinned v1 network | Stack peak per boot | Static DMEM headroom after stack reservation |
| --- | ---: | ---: |
| Speech flat | 320 B | 2,944 B |
| Speech GAP | 368 B | 10,880 B |
| Paderborn flat | 288 B | 6,188 B |
| Paderborn GAP | 336 B | 14,124 B |

An opt-in pass removes internal all-zero INT32 biases while preserving named output tensors. The pre- and post-pass IR matched the independent ONNX reference on 25 vectors. Changing the internal bias to a nonzero vector changed the tie case, and the pass retained that node. Both builds passed two RTL boots. On this fixture, planned workspace was 20 bytes before and 12 bytes after, stack-write depth was 192 bytes in both builds, and each measured inference was 13 cycles shorter. [Independent reference](../../evidence/k3-cc-import-20261207T125434Z-758026dd/receipt.json) · [Baseline RTL](../../evidence/k3-cc-v1-20261207T125443Z-42f6843b/receipt.json) · [Pass RTL](../../evidence/k3-cc-v1-20261207T125443Z-2580e588/receipt.json)

The classifier lowering validates the typed dependency schedule at entry and after enabled transformations. Directed mutations of tensor type, producer order and output definition all fail validation. The quantized head also passed 131 reference vectors and 24 scalar output checks per RTL boot. [Schedule controls](../../evidence/k3-cc-import-20261207T131005Z-7ac3a576/receipt.json) · [Quantized reference](../../evidence/k3-cc-quant-20261207T131007Z-d73db537/receipt.json) · [Quantized RTL](../../evidence/k3-cc-v1-20261207T131012Z-5097b9e7/receipt.json)

All four frozen networks now have firmware built by the public `fv cc compile` command. Speech GAP and Paderborn flat were added on 2026-12-10. Each package matched the independent ONNX logits and class in FaultSim and two Verilator boots, with stack peaks of 320, 368, 288 and 336 bytes. The deployment manifest previously listed only the registry recommendation for each dot width, which read as scalar even when the firmware was built with the packed flag. It now also records the applied path: DOT4 issues and scalar tail lanes per width, and RQNT8 or scalar requantization. Recompiling the four models produced packages byte-identical to the RTL-verified ones. The packed backend remains a whole-firmware flag. A first audit attempt stopped because it accepted only two RTL receipts while the ONNX receipt lists four models; its failure is kept. [Four-model audit](../../evidence/k8-scenario-b-audit-20261210T035958Z-8e1892f5/receipt.json) · [Applied kernels](../../evidence/k3-cc-applied-kernels-20261210T040055Z-01714da7/receipt.json) · [Stopped audit](../../evidence/k8-scenario-b-audit-20261210T033149Z-98715aac/receipt.json)

Reproduction from the repository root on Windows with the documented WSL toolchain:

```powershell
.tooling/fault-cc-env/Scripts/python.exe -B tests/run_scenario_b_onnx.py --hardware ../Fault_V2_Diamond/fault-v
python -B tests/run_scenario_b_gpio.py --model pu3_flat --hardware ../Fault_V2_Diamond/fault-v --verilator-wsl Ubuntu-D
python -B tests/run_cc_stack_rtl.py evidence/k8-scenario-b-audit-20261207T033622Z-0be05637/receipt.json pu3_gap --hardware ../Fault_V2_Diamond/fault-v --verilator-wsl Ubuntu-D
.tooling/fault-cc-env/Scripts/python.exe -B tests/run_cc_import.py --hardware ../Fault_V2_Diamond/fault-v
.tooling/fault-cc-env/Scripts/python.exe -B tests/run_cc_v1.py evidence/k3-cc-import-20261207T123828Z-fda5581e/dead-operation.onnx --hardware ../Fault_V2_Diamond/fault-v --vivado D:/Xilinx/Vivado/2022.2/bin
.tooling/fault-cc-env/Scripts/python.exe -B tests/run_cc_v1.py evidence/k3-cc-import-20261207T123828Z-fda5581e/dead-operation.onnx --hardware ../Fault_V2_Diamond/fault-v --vivado D:/Xilinx/Vivado/2022.2/bin --keep-dead-nodes
.tooling/fault-cc-env/Scripts/python.exe -B tests/run_scenario_b_gpio.py --model kws10_gap --hardware ../Fault_V2_Diamond/fault-v --verilator-wsl Ubuntu-D --onnx evidence/k8-scenario-b-onnx-20261207T123622Z-da4c8ddb/kws10_gap/model.onnx --packed
.tooling/fault-cc-env/Scripts/python.exe -B tests/audit_scenario_b.py --onnx evidence/k8-scenario-b-onnx-20261207T123622Z-da4c8ddb/receipt.json --rtl evidence/k8-scenario-b-gpio-20261207T130453Z-4c97e506/receipt.json evidence/k8-scenario-b-gpio-20261210T033214Z-d88507ae/receipt.json evidence/k8-scenario-b-gpio-20261210T035438Z-e74a2e2b/receipt.json evidence/k8-scenario-b-gpio-20261207T124347Z-8447eeda/receipt.json
.tooling/fault-cc-env/Scripts/python.exe -B tests/run_cc_applied_kernels.py evidence/k8-scenario-b-audit-20261210T035958Z-8e1892f5/receipt.json
```

## 逐 pass 稽核（CC02）

三個 graph pass 各自做前後驗證：匯入時的量化比例折疊（QLinearMatMul 比例轉為移位）、零偏置折疊、死節點消除。測試涵蓋 24 張隨機合法小圖與兩個封存分類頭。每次 pass 前後都檢查型別排程；最終輸出要等於 ONNX `ReferenceEvaluator`；每個保留下來的運算子，其輸入與輸出也要和原圖對應張量相同。三個階段的 IR 序列化在新的 Python 行程中重算，雜湊一致；關閉 pass 時排程不變。

每個 pass 都植入已知錯誤版本：移位多 1、折疊非零偏置、折疊命名輸出、刪掉活節點。62 個非等價突變全部被抓到。零偏置折疊共移除 33 個節點，死節點消除共移除 18 個。

稽核中發現 onnx 1.20.1 的 `ReferenceEvaluator` 在 QLinearMatMul 結果超出 INT8 時會溢位繞回，而 ONNX 運算子規格要求飽和。這 398 個向量改用照規格寫的 numpy 公式比對，該公式在其餘 1,240 個範圍內向量上與 ONNX 逐一相同。前三次稽核失敗都保留：第一次是這個參考實作差異；後兩次把只折掉死節點的等價突變誤算成漏抓。[逐 pass 稽核](../../evidence/k3-cc-pass-audit-20261210T073040Z-31845289/receipt.json)

```sh
cd tests && ../.tooling/fault-cc-env/Scripts/python.exe -B run_cc_pass_audit.py
```
