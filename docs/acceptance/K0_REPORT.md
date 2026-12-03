# K0 基準與首批驗證

## 硬體來源

回溯 Fault-V 1.0 的 GitHub main 與本機基準標籤，兩者均指向 `78ac5dafed39086dcfbdd36641ed08dff7d4b1d8`。Git 清冊列出 6,565 個路徑。起始及結束時都記錄了 Claude 的研究工作區，期間分支的工作狀態有變動。生態系直接從凍結 commit 讀取檔案。實驗產物寫在生態系的 `evidence/`，硬體原始碼、既有輸出與原始證據均由硬體工作區持有。

`fv1-asic-core` 使用 ASIC 的 UART CRC32 啟動路徑，`fv1-fpga-demo` 使用固定 ROM。22 個同名 RTL 檔案中有 13 個內容不同。兩份契約各核對 34 個 Git 檔案的 SHA-256，FPGA 的 32 項 build identity 均相符。Week26 H0/H1 的 599 個交付檔案和封存 ZIP 雜湊均相符。H0/H1 報告與套件屬歷史資料，本輪重新驗證的是交付物的位元組。原報告的 25 MHz／TT、3-RC 和功耗估算條件仍適用。

## 首批實驗

- 四個主機 unittest 通過。負控制涵蓋篡改契約雜湊、未發布 target、區域重疊及溢位、未知 capability、重複 opcode、非法 boot 與 MMIO base。
- ASIC 及 FPGA 各有 8 筆 CPU commit，PC、指令、rd、數值、寫回旗標與 golden 一致。兩者在 PC `0x20` 以 EBREAK 停機，cause `9`。這是同一段指令在兩套凍結 RTL 的執行，各自比對相同手算值。
- 使用 RV32I／ILP32 GCC 編譯 C 與組語啟動程式。驗證 ELF32 的入口為 `0x0`，保留 ELF、map、反組譯與 ROM。獨立模擬器和 ASIC CPU RTL 的 6 筆 commit 一致，DOT4 路徑傳回 `a0=54`。保留第一次 Windows→WSL 路徑轉譯失敗，以及修正後的真實收據。

## 範圍與後續門檻

CPU 測試台在 instruction bus 提供程式。上述 CPU 差分未涵蓋 ASIC UART、資料初始化、DMA、加速器交易或物理板。契約中的 job 細節、reset 記憶體行為與 cycle model 各依後續測試定案。FPGA 的既有映像只承載綁定 ROM；新程式部署須匹配實際硬體路徑。原版系統回歸另有獨立 run 目錄。

K1 接著要讓 SDK 產物經 ASIC 模擬載入路徑跑通資料初始化、DMA 和記憶體可觀察輸出。2.0 整合需核准的硬體契約、模型與資料分割，以及匹配映像和實板交接。四個 E2E、完整 Release Checker 與正式 FINAL_REPORT 維持原規範。最終展示另包含本機 FaultStudio、社群展示頁和實際操作動畫或錄屏。

## 可重跑位置

主機與契約命令見 `README.md`。CPU 批次由 `tests/run_rtl.py` 執行，C 路徑由 `tests/run_sdk_smoke.py` 重跑，歷史套件位元組核對由 `tests/check_w26.py` 執行。驗收表列出證據 ID。

## 同輪延伸驗證

- 自訂指令向量由固定 seed 產生，同一份 11,656 組向量各跑一次 ASIC 與 FPGA 執行單元，涵蓋 12 個操作，兩套 RTL 的數值差異均為 0。首次測試台在解除 reset 的同一個時間點讀取 ready，保留該失敗。修正測試台等待組合訊號穩定後重跑，向量與數值門檻相同。
- 原 ASIC SoC 回歸從凍結 commit 擷取檔案到本機生態系目錄，用原版 testbench 跑完兩種記憶體延遲模式，各 372 組，共 744 組。這筆是原版 RTL 的新執行收據，單獨追蹤 FaultSim 全 SoC 差分與 B0–B2。
- FaultLab 核對 CWRU 40 個本機原檔和 Speech Commands v0.02 封存。後者的 validation 清單含 9,981 筆、test 含 11,005 筆，兩清單的 speaker ID 交集為空。這筆只驗證入口資料與兩份附帶清單，正式模型、資料分割及 train 洩漏稽核另行驗收。
