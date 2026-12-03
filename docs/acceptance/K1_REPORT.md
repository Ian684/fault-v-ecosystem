# K1 從 UART 到 ASIC SoC 的端到端驗證

## 韌體與 ASIC RTL

使用釘選的 Fault-V 1.0 Git commit `78ac5dafed39086dcfbdd36641ed08dff7d4b1d8`。GNU 工具鏈以 RV32I／ILP32 建置 564 bytes 的 IMEM 韌體，ELF 入口為 `0x0`，資料區為 16 bytes，BSS 為 4 bytes。兩次獨立建置的韌體和 UART 封包 SHA-256 相同。SDK 以連結後的 ELF 資料產生 DMEM 初始化指令。詳見 [ADR 0003](../adr/0003-harvard-firmware-startup.md)。

用原版 `fault_v_asic_top` 接收序列訊號，測試台以 217 個時脈週期傳送每個 UART bit。CRC 錯誤封包未觸發 CPU 取指。有效封包分別在初次及再次重設後執行，兩次都完成下列檢查。

- 韌體先送出來源和目的重疊的 DMA 請求，核對錯誤旗標、零進度及清除後狀態。正常請求從 DMEM 讀取四個 word，逐一寫入 scratchpad。獨立模型與 RTL 的八筆可觀察 DMA 交易順序與欄位相符。
- DOT4 結果為 3，寫入堆疊位址 `0x10003ffc`。UART 傳出 `D`，GPIO 為 5，EBREAK 停在 `0x38`，debug status 為 `0x1205`。
- 韌體在第一次執行結束前把 .data 的首字清為 0 並把 .bss 旗標改為 1，第二次啟動因而能檢查兩區均由 startup 恢復。兩次 RTL 執行各提交 133 筆指令。

FaultSim 的 DMA 模型在讀取狀態時完成傳輸。這輪驗收比對的是外部與記憶體交易、輸出及終止狀態。即使本例 RTL 與模型的提交數一致，仍應使用 RTL 或實板量測延遲。任意指令、完整 MMIO、DMA 擁有權與加速器控制仍依 K2 標準驗證。

## B0–B2 原版重現

在釘選的 FPGA RTL 與原版固定 ROM 上重跑，核對 12 次執行的 1,836 個 UART 位元組、核心週期計數，以及 DMA／加速器啟動次數。時脈設定為 50 MHz。週期邊界是測試程式的開始取指至結束取指，UART 另行驗證。

| 固定輸入 | B0 RV32I | B1 custom | B2 stream |
| --- | ---: | ---: | ---: |
| 0 | 58,791 | 11,541 | 11,304 |
| 1 | 58,995 | 11,577 | 11,340 |
| 2 | 58,893 | 11,559 | 11,322 |
| 3 | 58,971 | 11,577 | 11,340 |

這些是四組固定合成輸入的 RTL 週期。實板計數、正式共同工作負載、輸入彙整及統計比較各自需要後續證據。原 ASIC 的 744 組回歸已於 K0 重跑。

## 資料與後續

[共用資料盤點](../baseline/PRIMARY_DATA.md)保留兩域身份、來源與凍結狀態。正式 primary 模型與 train/tune/test 身份需要硬體端核准後接入。下一階段將擴大 RV32I 標準指令差分、MMIO 與 DMA 的正負案例，並整合共同基準韌體。

## 外部核心起跑驗證

B4 PicoRV32 釘選 `ef203c2b0a3fb793280f5114941416c425c5b461`。B5 CV32E40P 釘選 `360d272898d81806be3377193870dbf83a3ea79f`（v1.8.3），組態開啟 `COREV_PULP`，FPU 關閉。兩套核心通過編譯、elaboration 及相同 RV32IM 測試程式，依序寫出乘積 85、商 3、餘數 2。CV32E40P 第一次因上游模組沒有預設 timescale 而在 XSim elaboration 停止，保留失敗收據。以 XSim 選項指定預設 `1ns/1ps` 後通過，RTL 檔案保持原樣。此次只執行標準乘除指令，XPULP SIMD 工作負載、外部核心週期比較與 FPGA 合成仍待正式基準。來源與授權檔的雜湊見原始收據。[PicoRV32](https://github.com/YosysHQ/picorv32) · [CV32E40P](https://github.com/openhwfoundation/cv32e40p)

| 驗證 | 本機收據 |
| --- | --- |
| ASIC SoC 與獨立模型 | [k1-soc-20261203T101653Z-44a77565](../../evidence/k1-soc-20261203T101653Z-44a77565/receipt.json) |
| B0–B2 固定 CNN | [v1-cnn-20261203T101811Z-58b6d760](../../evidence/v1-cnn-20261203T101811Z-58b6d760/receipt.json) |
| B4/B5 RTL 起跑 | [k1-external-20261203T102257Z-7236bc95](../../evidence/k1-external-20261203T102257Z-7236bc95/receipt.json) |
