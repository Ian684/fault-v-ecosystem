# Fault-V Ecosystem 開發狀態

2026-12-03。K0、K1 已完成，K2 進行中。成果、測試收據與展示素材留在 `E:\Codex\fault-v-ecosystem`。指定 GitHub 名稱仍為 `Ian684/fault-v-ecosystem`。

- Fault-V 1.0 依 `78ac5dafed39086dcfbdd36641ed08dff7d4b1d8` 維護分離的 ASIC UART 與 FPGA 固定 ROM 契約。K1 的 SDK→FaultSim→ASIC SoC RTL 路徑與 B0–B2 回歸已重跑，B4／B5 真 RTL 起跑測試已通過。
- 194 組 CPU 定向案例在 ASIC／FPGA 凍結 RTL 均通過，比對提交、寫入與終止欄位。釘選的 Spike 標準指令差分比對 104,995 筆有效退休，零差異。
- 十份不同 SDK 韌體通過模擬及追蹤重播，七個範例有 RTL 執行收據。新 .fvp 驗證、可回復 CPU snapshot、模擬步數界線及 raw trace 保留。原版 UART boot 重跑通過 CRC、timeout、frame error、reset 等案例。
- ASIC 串流 DOT4 正向案例與 DMA 正負案例已有原始收據。完整 MMIO／DMA ownership 與獨立全 SoC differential 仍依 K2 驗收。

80 項必驗目前 **14 項 PASS、9 項 PARTIAL、57 項 NOT_RUN**。8 項選配維持 NOT_RUN。K2 還有一般 SDK/runtime 支援、原創全 SoC 差分、正式共同 benchmark 負載與後續共用資料驗收。

Claude 本機 ADR-0011 將語音主模型更新為 speech_c／256 samples（32 ms），ADR-0012 改採 Paderborn 為次領域，CWRU 保留作 pilot 與工程回歸。已記錄 owner 對 Paderborn 參賽與展示用途的確認，16 份壓縮檔的 SHA-256 與 1,280 個樣本成員名單已留存。正式凍結 manifest、Paderborn 軸承層級切分及樣本內容驗證仍待。GAP pilot 的 B4 原始日誌已核對 608,113 cycles 穩態中位數與 16/16 標籤一致。2.0 硬體契約與實板交接、H2、四個完整 E2E、正式 Release Checker、FINAL_REPORT 及本機展示仍列入原驗收範圍。
