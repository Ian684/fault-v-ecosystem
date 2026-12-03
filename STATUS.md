# Fault-V Ecosystem 開發狀態

2026-12-03。K0 的 7 項驗收已登錄，K1 已開始。整體狀態為 `IN_PROGRESS`。本機工作目錄為 `E:\Codex\fault-v-ecosystem`，指定 GitHub 名稱為 `Ian684/fault-v-ecosystem`。成果、證據與展示素材都留在本機。

## 本輪結果

- 兩份開發規範已鎖定 SHA-256。原版硬體釘選 `78ac5dafed39086dcfbdd36641ed08dff7d4b1d8`。ASIC／FPGA 目標分開，FPGA 舊映像採固定 ROM。
- 真實 XSim CPU 差分在兩套目標各通過 8 筆指令提交。GNU 工具鏈產出的 C 程式在 ASIC CPU 差分通過 6 筆提交，回傳 54。
- 12 條自訂指令的 11,656 組向量分別跑過兩套 RTL 執行單元，數值差異為 0。原 ASIC SoC 的 744 組回歸已實際重跑並通過。
- Week26 H0/H1 的 599 個檔案和原交付封存雜湊經本輪確認。這筆證據的範圍是歷史產物完整性。
- FaultLab 盤點了 40 個本機 CWRU 檔案，雜湊相符。Speech Commands v0.02 原始封存與兩份官方清單已記錄。驗證與測試清單之間的 speaker 重疊為 0。正式授權清冊、訓練及其他分割、主模型凍結仍待共同確認。
- ASIC UART loader RTL 拒絕錯誤 CRC。之後以實際 C 韌體生成的 38-byte 合法封包啟動，逐字核對全部 4,096 個 IMEM word，包含程式及清零的尾端。這筆測試的執行邊界到 loader 的 IMEM 寫入介面。

## 驗收與依賴

80 項必驗中，9 項 PASS、4 項 PARTIAL、67 項 NOT_RUN。8 項選配均為 NOT_RUN。明細在 `docs/acceptance/ACCEPTANCE.csv`，驗收條文沿用兩份規範。Phase 1 接著要處理資料初始化、實際 SoC 載入及 DMA 路徑，再接既有 B0–B2 基準和外部核心。

2.0 仿真與實板整合需核准的版本契約、凍結資料／模型、匹配映像與實板交接。H2 及正式跨 repo 研究成果依硬體端進度收件。完整 Release Checker、四個 E2E、`FINAL_REPORT.md` 與正式展示仍列入後續 Gate。展示另追蹤本機 FaultStudio、社群展示頁和操作動畫／錄屏，見 `docs/coordination/SHOWCASE.md`。
