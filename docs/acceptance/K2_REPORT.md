# K2 第一輪可重跑驗證

後續資料決策已轉入[共用資料盤點](../baseline/PRIMARY_DATA.md)。下方 CWRU 說明保留為本輪當時的紀錄。

## RV32I 與 Fault-V 自訂指令

同一套 194 組定向案例在凍結的 ASIC 與 FPGA CPU RTL 分別執行。每套比較 913 筆提交／寫入紀錄及 194 筆終止紀錄。案例涵蓋算術與分支邊界、byte／halfword／word 存取、x0、未對齊、存取錯誤、非法編碼與 12 條自訂指令。FaultSim 模型與 RTL 在所比對欄位均無差異。

以獨立釘選的 Spike 執行一份 1,408-word、種子 `0x465632` 的 RV32I 程式。在 105,000 筆上限中排除 5 筆 Spike 啟動 trampoline 後，逐筆比對 104,995 筆正式工作負載退休。比對 PC、機器碼、暫存器寫回及資料讀寫，零差異。這裡的樣本數是該確定性程式的有效退休筆數。原版 SoC 限制與自訂指令依上方 RTL 案例驗證。[Spike 重建說明](../baseline/SPIKE.md)

## SDK、封裝、與重播

- 兩個 C 範例與八個獨立組語範例共十份不同的 ELF／IMEM 韌體，均可封裝、執行與重播。七個範例有真實 RTL 執行收據，其中五個組語範例透過 ASIC UART 啟動。
- 封裝讀取 ELF 32-bit program／section headers，驗證 target、ABI、配置容量、ROM 指令與分段雜湊。範例 ELF 驗證拒絕逾 40 種格式與身份異常，並拒絕跨 ASIC／固定 ROM FPGA 套用。模型資產與完整建置 provenance 的封裝規模繼續追蹤 SDK03。
- 十份不同 ROM 的真實 trace 分別重播；測試可抓到竄改值與截斷。功能 snapshot 在 DMA 擁有記憶體期間儲存、回復並重新執行，回復後比對完整 CPU suffix 和 DMA 交易。CLI 限制執行步數與交易記錄容量。
- 重跑原 ASIC UART boot regression，覆蓋 CRC、零長度、超限、frame error、timeout、reset、短程式清零及最大映像。該回歸沿用原測試台的加速 UART／timeout 參數；本輪另以 217 clocks/bit 重跑完整 SDK SoC 通路。
- 新例程在 ASIC 串流 DOT4 讀四個來源 word，寫入 scratchpad 的結果為 `0xfffffffb`（−5）。獨立模型與兩次 UART 啟動的 RTL 交易相符。競用、無效 DMA 與 reset 的功能測試已補上；RTL 逐週期仲裁、廣泛 ownership 負控制與 100 個原創全 SoC differential 仍待後續。

## 證據與目前依賴

| 驗證 | 本機收據 |
| --- | --- |
| ASIC／FPGA CPU 定向 | [k2-isa-20261203T105153Z-b6295ba7](../../evidence/k2-isa-20261203T105153Z-b6295ba7/receipt.json) |
| Spike 標準差分 | [k2-spike-20261203T105153Z-9f09e468](../../evidence/k2-spike-20261203T105153Z-9f09e468/receipt.json) |
| 十份封裝重播與主機測試 | [k2-replay-20261203T105025Z-deb2f307](../../evidence/k2-replay-20261203T105025Z-deb2f307/receipt.json) |
| 原版 UART boot regression | [k2-boot-20261203T105121Z-7ff429a8](../../evidence/k2-boot-20261203T105121Z-7ff429a8/receipt.json) |
| 串流 DOT4 | [k2-sdk-20261203T104835Z-37ec1013](../../evidence/k2-sdk-20261203T104835Z-37ec1013/receipt.json) |

Claude 的本機 ADR-0010 記錄 Speech Commands kws10 為主、CWRU fault9 為次。正式模型與資料的共同凍結 manifest 尚待硬體端完成。CWRU 官方頁提供資料下載與收集說明；本輪查核未找到資料授權條款，已向使用者請求授權依據或是否協調替代資料。Held-out 評估待共同凍結與使用依據明確後再執行。[CWRU 官方資料來源](https://engineering.case.edu/bearingdatacenter/download-data-file)

## 測試集獨立推論（LAB02）

FaultLab 新增 `int8_reference.py`，依凍結數值契約 §1–§3 重寫向量化 INT8 與 FP32 推論，不使用硬體端的串流引擎。資料讀取器、模型、FP32 權重和公布結果都從凍結提交讀取並核對雜湊；torch 只用來把 `.pt` 解成陣列。

| 模型 | 測試樣本 | INT8 正確 | INT8 準確率 | macro-F1 | FP32 正確 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 語音 flat | 4,074 段 | 2,675 | 65.66% | 0.6561 | 2,818 |
| 語音 GAP | 4,074 段 | 2,634 | 64.65% | 0.6456 | 2,557 |
| Paderborn flat | 59,136 窗 | 32,240 | 54.52% | 0.5186 | 32,240 |
| Paderborn GAP | 59,136 窗 | 27,481 | 46.47% | 0.4602 | 27,362 |

四個模型的混淆矩陣逐格等於硬體端公布值，FP32 準確率、Paderborn 各軸承準確率與兩種 bootstrap 信賴區間也完全相同。20 個冷、暖視窗的 logits 與凍結 oracle 相同。480 份 Paderborn 原始 `.mat` 重新解碼後與快取逐值相同。說話者與軸承在 train、tune、test 之間沒有重疊。

兩組故意錯誤的語音 flat 模型都無法重現公布矩陣：權重方向未反轉時只剩 1,295 筆正確，第一層 shift 加一時為 2,489 筆。兩次完整執行的預測與 logits 雜湊相同。這是只供稽核的重跑，沒有任何模型、門檻或凍結決定依賴它。語音 flat 比 FP32 低 3.51 個百分點，仍未達 2 個百分點上限；Paderborn 的泛化不足也維持原判。

[完整重跑](../../evidence/k2-lab-test-reference-20261210T041302Z-9b5a5d88/receipt.json) · [首次執行](../../evidence/k2-lab-test-reference-20261210T040823Z-474d6fd0/receipt.json)

```powershell
python -I -B tests/run_lab_test_reference.py --hardware ../Fault_V2_Diamond/fault-v --data ../Fault_V2_Diamond/data --torch-python ../Fault_V2_Diamond/venv/Scripts/python.exe
```
