# Fault-V Ecosystem 開發狀態

最後更新：2026-12-23。舊紀錄原文在 [STATUS_ARCHIVE_2026-12.md](STATUS_ARCHIVE_2026-12.md)；逐項條件、證據與限制以 [ACCEPTANCE.csv](docs/acceptance/ACCEPTANCE.csv) 為準。

## 現在的狀態

- 必驗 80 項：76 PASS、4 PARTIAL。選配 8 項：6 PASS、2 REJECTED_OPTIONAL（O03、O04）。
- 發行預檢：`RELEASE_BLOCKED`，沒有收據錯誤。擋住的是下表四列加實板見證。
- 只在本機開發，沒有 remote，沒有 push、tag 或發布。
- 生態系最近一次上板是 2026-12-21（G10b），沒有留下 runner、金鑰或權限。2026-12-23 起板子由硬體端使用，測修正後的韌體。

| 還沒完成 | 在等誰 | 等什麼 |
|---|---|---|
| LAB04 外部核心正式比較 | owner | 核准登記。[草稿](docs/adr/0052-lab04-registration.md)寫好了，開頭有中文摘要。核准後這邊跑 360 個 RTL 模擬（約 1.5 小時，不用板子），再由硬體端稽核 |
| INT05 完整研究流程 | LAB04 | 只剩外部核心的正式比較。H2C 已定案，PPA 由這邊獨立重算，全部相符（[ADR 0053](docs/adr/0053-h2c-core-signoff-audit.md)、[ADR 0056](docs/adr/0056-h2c-final-chip-audit.md)） |
| REL03 發行判定 | 其他列 | LAB04、INT05 通過並完成實板見證 |
| REL04 最後的發行包 | 其他列 | 其餘必驗列全部通過，由 owner 核准 |
| 實板見證 | owner | 格式已核准（[ADR 0047](docs/adr/0047-board-attestation.md)）。最後一次上板後，看過清單再回答五題、寫一句陳述、附上設備紀錄 |

同樣的內容可以隨時重算：`python -B fv.py lab release-check --target fv1-asic-core --spec <規格檔> --explain`，或在 FaultStudio 按「核對發行進度」。

## 已經做到的

| 範圍 | 結果 |
|---|---|
| 目標 | `fv2-pynq-k4_75`（預設）與 `fv2-pynq-h2t-k4_62` 都是 ACTIVE；v1 兩個目標不變 |
| 實板 | k4_75 17 個案例、h2t 20 個案例全部通過；G8 語音 12,000 個視窗加 30 分鐘壓力測試 0 不一致；G10 語音三種設定共 39,936 個 hop、G10b 心電圖 274,750 個完整視窗全部正確 |
| 研究重算 | G10 的 R01、R05 成立，R02、R03、R04 不成立；G10b-R 成立，G10b-J 不成立。都由生態系從原始紀錄重算，與硬體端一致 |
| 晶片設計 | H2 與 H2C 的簽核由原始報告重算；H2C 定案版另外直接讀網表和版圖核對。都屬於佈線結果，沒有晶片 |
| 發行流程 | 乾淨 checkout 5 分鐘內重跑完、來源封存、SBOM、預檢與竄改測試都有；最後一步已在假設資料上演練 |

各套件的版本與細節在 [FINAL_REPORT.md](FINAL_REPORT.md)，架構在 [ARCHITECTURE.md](ARCHITECTURE.md)。

## 要記得的限制

- 心電圖模型幾乎認不出 HYP：392 個視窗，主模型答對 0 個，對照模型 8 個。整體準確率 67.67% 看不出這個弱點。FINAL_REPORT 沒有寫這點（owner：「先不用」）。
- 語音主模型 INT8 比 FP32 低 3.51 個百分點，超過 2 點的上限。軸承模型對沒看過的軸承泛化不足。
- 實板證據只限實際跑過的目標與設定。預設目標沒有中斷，也沒有憑證輸出。
- 沒有實測能量、第四個資料集、100 MHz 或晶片。H2 只在 TT 簽核，50 MHz 沒達到。H2C 用了 OpenRAM 的 SRAM，不能直接送件；SRAM 只有典型角落的時序資料。
- 1.0 的 DOT4 引擎後端只在 RTL 模擬驗證過，還沒有上板。
- 中繼的安全審查由 Claude 用自寫測試完成，不是人工審查。新版 agent 還沒在真板上跑過。
- LAB04 試跑（開發資料，不算驗收）：`ecg5_gap` 每次推進 32 個取樣時，B5（CV32E40P 加 Xpulp）和 B10 一樣快，那一格預期不能宣稱贏。B5 在合成估計中也達不到 50 MHz，它的週期數不能直接換算成 50 MHz 的時間。

其他限制見 [LIMITATIONS.md](LIMITATIONS.md)。

## 最近的變更

2026-12-23（都不改任何驗收列的狀態）：

- **H2C 定案版的獨立稽核**（[ADR 0056](docs/adr/0056-h2c-final-chip-audit.md)，[收據](evidence/k8-h2c-wrapper-audit-20261223T040605Z-0a62f37b/receipt.json)）。硬體端已定案：核心 so3 加外框 ws3。這次不只看報告，也用自己寫的程式直接讀封存的網表和版圖：
  - 自己做 LVS：從版圖抽取的網表和簽核網表是同一個電路，409,654 個單元、1,909,005 個接腳逐一對上。
  - 檢查用的版圖（GDS）和算時序用的版圖（DEF）有相同的 2,468,814 個圖形，精確到 1 nm。
  - 標準單元和 PDK 相同。SRAM 比原始 OpenRAM 巨集少一條沒有接到任何東西的金屬條，是 week 25 修剪掉的。
  - 核心放進外框後沒有改變：80,424 個邏輯單元、223,709 個輸入的來源都相同。外框的 240 個輸出照 RTL 運作。
  - 25 MHz 典型角落 setup +10.483 ns、hold +0.197 ns；九個角落加 5% 保守係數都過，最小的 hold 是 0.0151 ns。
  - 56 種改過的輸入全部被拒絕。這顆晶片因為用了 OpenRAM，不能直接送件。
- 核心簽核 so3 的稽核（[ADR 0053](docs/adr/0053-h2c-core-signoff-audit.md)，[收據](evidence/k8-h2c-signoff-audit-20261223T040700Z-27514d6e/receipt.json)）：12,565 個比對點證明 RTL 和簽核網表相同，網表跑 4 個語音 hop 的答案和我們自己的參考程式一樣，面積從網表重數。
- **1.0 晶片用 DOT4 引擎跑神經網路**（[ADR 0054](docs/adr/0054-engine-backend-and-clocked-faultsim.md)，[收據](evidence/v1-timed-rtl-20261222T222454Z-73c72555/receipt.json)）：`fv cc compile --backend engine`。語音網路快 25 倍、軸承網路快 18 倍以上（只算網路本身，RTL 模擬）。25 MHz 時，0.512 秒的語音含輸入只要 0.325 秒，跟得上即時。還沒有上板跑過。
- **FaultSim 有時鐘了**（同一份 ADR）：CPU、DMA、DOT4 引擎搶記憶體的時間都照 RTL 的規則計算。四個網路、120 個隨機程式和 FaultOS 範例逐條比對，每條指令的週期和數值都和 RTL 相同。另外 85 份舊 RTL 紀錄（共 1.586 億條指令）的指令數、標記之間的週期和輸出也全部相符。
- `fv v2 prove`（[ADR 0051](docs/adr/0051-proof-for-every-input.md)）：證明一份編譯好的 2.0 映像對**每一種輸入**都和模型一致，不一致時給出真的會出錯的輸入。40 個隨機網路的 137 份映像和 12 份跑過 RTL 的映像都證明成功；故意改壞的沒有一份被誤判為正確（[收據](evidence/prove-v2-20261222T172639Z-f405d3ec/receipt.json)）。
- **發行流程修好了**（[ADR 0055](docs/adr/0055-release-flow-clean-checkout.md)）。它從 12-21 起就跑不完，沒有人發現。原因是測試分行程、有些檔案不在 Git，以及 FaultOS 範例換了新驅動後沒有在 RTL 上重跑。現在乾淨複本 5 分 12 秒跑完，兩台主機各 601 項測試（[收據](evidence/k9-release-profile-20261223T032109Z-afbc3ea9/receipt.json)）。
- 測試補強：模擬器、除錯器、韌體檢查、編譯器讀檔和 Studio 建置的拒絕條件，逐一拿掉都會有測試發現；沒有的都看過並記在 [RUNBOOK](docs/RUNBOOK.md)。單元測試從 451 項增加到 620 項。
- FaultStudio：可以選引擎後端、看兩個 2.0 板子每個 hop 的週期數、按一下做「對所有輸入」的證明。
- LAB04 的登記草稿（[ADR 0052](docs/adr/0052-lab04-registration.md)）：4 個格子、3 個外部核心、30 位病患。執行和稽核的程式都用雜湊鎖住，沒有 owner 核准就不會打開測試資料。
- 硬體端的新消息（用 git 核對過）：韌體的計數限制修好了，兩份 2.0 目標檔在 `ea5d701` 重新發出（韌體 `adf656b`）。現有的實板證據綁在舊版，所以這裡的釘選還沒有換，等 owner 決定。

2026-12-22（都不改任何驗收列的狀態，細節在封存檔）：

- 八個套件和 `fv.py` 掃描一遍並修正，新增隨機對照測試（[ADR 0049](docs/adr/0049-random-tests-and-package-scan.md)）；發行關卡的每個拒絕條件都有測試，2.0 序列器有了可執行的模型（[ADR 0050](docs/adr/0050-gate-tests-and-sequencer-model.md)）。
- LAB04 心電圖試跑（[ADR 0048](docs/adr/0048-lab04-ecg-pilot.md)），只用開發資料。
- 實板見證的格式由 owner 核准（[ADR 0047](docs/adr/0047-board-attestation.md)），還沒有正式見證。
- 發現硬體端韌體的長時間計數限制，硬體端已在 2026-12-23 修正。

2026-12-21：G10b 上板與重算完成，O07、LAB11 改為 PASS，FINAL_REPORT 經 owner 核准。
