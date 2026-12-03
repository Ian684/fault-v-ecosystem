# Fault-V Ecosystem 開發狀態

2026-12-03。K0 與 K1 已完成，已開始 K2 的原版基準及驗證工作。整體仍為 `IN_PROGRESS`。工作目錄是 `E:\Codex\fault-v-ecosystem`，指定 GitHub 名稱是 `Ian684/fault-v-ecosystem`。成果、證據與展示素材留在本機。

## 目前成果

- 兩份發展規範各以 SHA-256 鎖定。Fault-V 1.0 釘選 `78ac5dafed39086dcfbdd36641ed08dff7d4b1d8`，分別維護 ASIC UART 與 FPGA 固定 ROM 契約。
- 完成真實 SDK→FaultSim→ASIC SoC RTL 路徑。兩次獨立建置得到相同的 564 bytes 韌體。原版 RTL 拒絕 CRC 錯誤封包，兩次有效 UART 啟動均完成 .data／.bss 初始化、重疊 DMA 拒絕、四個 word 的 DMA 搬移、DOT4／堆疊、UART、GPIO 及 EBREAK 終止檢查。
- 兩套 v1 CPU 的原始黃金測試重跑通過。K0 另有 12 條自訂指令、11,656 組向量在兩套 RTL 零差異，以及原版 ASIC SoC 744 組新回歸。
- B0–B2 的原版 FPGA RTL 各跑四個固定輸入，共 12 次，逐一核對 1,836 個 UART 位元組。PicoRV32 與 CV32E40P 已取得釘選原始碼，外部 core 初步驗證及限制見 [K1 報告](docs/acceptance/K1_REPORT.md)。
- FaultLab 已核對 CWRU 與 Speech Commands v0.02 的本機身份。兩域角色、primary 模型及完整 split freeze 等待共同確認。[資料盤點](docs/baseline/PRIMARY_DATA.md)

## 驗收與依賴

80 項必驗中，10 項 PASS、9 項 PARTIAL、61 項 NOT_RUN。8 項選配均為 NOT_RUN。K2 優先擴大標準 ISA 差分、完整 MMIO／DMA 案例、SDK 範例與可攜封裝；B3–B5 的正式共同負載及 FPGA 合成依基準條件驗證。

2.0 整合仍需核准的版本契約、凍結資料／模型、匹配映像與實板交接。正式 Release Checker、四個端到端場景、`FINAL_REPORT.md`、本機 FaultStudio、社群展示頁和操作動畫／錄屏仍列入最終交付。
