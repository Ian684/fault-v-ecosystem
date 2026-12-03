# Fault-V Ecosystem 開發狀態

2026-12-03。K0、K1 已完成，K2 進行中。成果、測試收據與展示素材留在 `E:\Codex\fault-v-ecosystem`。指定 GitHub 名稱仍為 `Ian684/fault-v-ecosystem`。

- Fault-V 1.0 依 `78ac5dafed39086dcfbdd36641ed08dff7d4b1d8` 維護分離的 ASIC UART 與 FPGA 固定 ROM 契約。K1 的 SDK→FaultSim→ASIC SoC RTL 路徑與 B0–B2 回歸已重跑，B4／B5 真 RTL 起跑測試已通過。
- 194 組 CPU 定向案例在 ASIC／FPGA 凍結 RTL 均通過，比對提交、寫入與終止欄位。釘選的 Spike 標準指令差分比對 104,995 筆有效退休，零差異。
- 十份不同 SDK 韌體通過模擬及追蹤重播，七個範例有 RTL 執行收據。新 .fvp 驗證、可回復 CPU snapshot、模擬步數界線及 raw trace 保留。原版 UART boot 重跑通過 CRC、timeout、frame error、reset 等案例。
- ASIC 串流 DOT4 正向案例與 DMA 正負案例已有原始收據。完整 MMIO／DMA ownership 與獨立全 SoC differential 仍依 K2 驗收。
- FaultNN 已實作可攜式 INT8 算子、固定形狀 MatMul、INT32 向量操作和因果串流 Conv1D。UBSan 下與獨立 Python 整數參考比對 24,007 個案例、498,597 個輸出，結果一致。新版 RV32I 範例在釘選的 ASIC RTL 上通過兩次 UART 啟動。
- FaultSDK 的 12 個 v1 自訂指令 wrapper 已在釘選的 ASIC RTL 上驗證。DOT、Dense、Conv1D 各量測 3 種 shape。packed 版在 8 種 shape 較快，長度 3 的 DOT 採 scalar。規劃器對缺實測的 shape 回退到 scalar。

80 項必驗目前 **15 項 PASS、14 項 PARTIAL、51 項 NOT_RUN**。8 項選配維持 NOT_RUN。K2 還需完成算子支援矩陣、SDK/runtime 支援、全 SoC 差分和共同 benchmark 驗收。

Claude 已凍結語音主模型和 32 ms hop。Codex 獨立核對 13 份檔案和 train、tune、test 的說話者分組，交集均為零。Paderborn 已檢查 1,280 筆錄音與軸承分組。Claude 現行 loader 的長度限制會拒絕 17 筆，次領域凍結前待處理。CWRU 供 pilot 與工程回歸。GAP pilot 的 B4 原始日誌已核對 608,113 cycles 穩態中位數與 16/16 標籤一致。

語音一次性測試已完成。獨立核對混淆矩陣後，flat INT8 為 65.66%，較 FP32 下降 3.51 個百分點，未達 2 個百分點的上限。GAP QAT INT8 為 64.65%，增加 1.89 個百分點。ADR 0007 的 flat QAT 候選已完成六個 epoch，3,703 段 tune 的 INT8 準確率從原版 66.73% 升到 71.43%，候選 FP32 為 70.16%。保留原凍結與正式測試結果。新候選尚待共同審查。

2.0 硬體契約與實板交接、H2、四個完整 E2E、正式 Release Checker、FINAL_REPORT 及本機展示仍列入原驗收範圍。K8 實板階段需要 PYNQ-Z2。
