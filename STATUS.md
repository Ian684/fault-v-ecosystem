# Fault-V Ecosystem 開發狀態

最後更新：2026-12-23。舊紀錄原文在 [STATUS_ARCHIVE_2026-12.md](STATUS_ARCHIVE_2026-12.md)；逐項條件、證據與限制以 [ACCEPTANCE.csv](docs/acceptance/ACCEPTANCE.csv) 為準。

## 現在的狀態

- 必驗 80 項全部 PASS。選配 8 項：6 PASS、2 REJECTED_OPTIONAL（O03、O04）。
- **`ECOSYSTEM_COMPLETE`**（2026-12-23）：80 項必驗全部通過，發行檢查是 `RELEASE_CANDIDATE`、沒有阻擋，沒有已知未解的 Critical 或 High 錯誤，owner 已核准最終報告（[核准紀錄](evidence/owner-approval-20261223-rel05-closing/receipt.json)）。
- 2.0 兩個目標已換成修好計數錯誤的韌體（硬體 `adf656b`），模擬和上板全部重跑通過（[ADR 0058](docs/adr/0058-repin-fixed-firmware.md)）。
- owner 核准後，`main` 在 2026-12-23 推到公開倉庫 [Ian684/fault-v-ecosystem](https://github.com/Ian684/fault-v-ecosystem)。沒有 tag 或 GitHub release。最終報告裡兩句過時的「沒有 push」已改正並由 owner 核准（[核准紀錄](evidence/owner-approval-20261223-rel05-pushed/receipt.json)）。
- 結案後加了五項給使用者的功能（見「最近的變更」），都在公開倉庫的 `main`。最終報告和發行包沒有改，內容仍是結案時的版本。
- 生態系最近一次上板是 2026-12-23 深夜（軸承異常警報，K4_75，直接執行和從 FaultStudio 頁面執行都通過），做完已清除，沒有留下檔案、金鑰或權限。

沒有未完成的必驗項目。tag 和 GitHub release 沒有做，要 owner 另外核准。整個 Fault-V 2.0 是否結案由硬體專案判定，目前是 `ENGINEERING_COMPLETE / RESEARCH_NOT_SUPPORTED`，這裡不主張 `FAULT_V_2_COMPLETE`。

同樣的內容可以隨時重算：`python -B fv.py lab release-check --target fv1-asic-core --spec <規格檔> --explain`，或在 FaultStudio 按「核對發行進度」。

## 已經做到的

| 範圍 | 結果 |
|---|---|
| 目標 | `fv2-pynq-k4_75`（預設）與 `fv2-pynq-h2t-k4_62` 都是 ACTIVE；v1 兩個目標不變 |
| 實板 | k4_75 17 個案例、h2t 20 個案例全部通過；G8 語音 12,000 個視窗加 30 分鐘壓力測試 0 不一致；G10 語音三種設定共 39,936 個 hop、G10b 心電圖 274,750 個完整視窗全部正確 |
| 和標準核心比較 | 同一個心電圖模型、同樣 30 位病患：和 B0 到 B5 六種基準的 24 組比較中，2.0（B10）有 23 組週期比較少，1 組平手。最強的外部核心 B5 在主要格子需要 6.36 倍週期。31,500 + 31,500 個 hop 全對，六種基準的 720 次執行在實板上和模擬逐週期相同（[報告](docs/acceptance/LAB04_REPORT.md)） |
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
- 中繼的安全審查由 Claude 用自寫測試完成，不是人工審查。新版 agent 已在 2026-12-23 的上板用過，重送機制也在板上測過。
- LAB04 比的是時脈週期，不是時間或耗電。`ecg5_gap` 每次推進 32 個取樣時，B5（CV32E40P 加 Xpulp）和 B10 一樣快，那一格沒有宣稱贏。B5 在這塊 FPGA 上只跑到 40 MHz，其他核心是 50 MHz。

其他限制見 [LIMITATIONS.md](LIMITATIONS.md)。

## 最近的變更

2026-12-23 深夜，結案之後：加了五項功能，不改任何驗收列的狀態，也沒有動最終報告。

- 自動測試與安裝：每次推送都在 GitHub 的 Ubuntu 和 Windows 上跑單元測試；`pip install .` 後在任何資料夾都能用 `fv`。
- 放自己的模型：`fv cc import` 讀 PyTorch 匯出的 ONNX，轉成 INT8，並說明答案差多少（[ADR 0059](docs/adr/0059-import-trained-networks.md)）。
- 最慢時間：`fv v2 time` 給出每一種輸入、不論跑多久的時間上限。FaultSim 的 2.0 週期和 RTL 逐指令相同；7,144 段隨機網路的執行都沒有超過上限（[ADR 0060](docs/adr/0060-time-bound.md)）。
- 一條龍：FaultStudio 的「放上你的模型」頁，從模型檔到 PYNQ-Z2。軸承異常警報最慢 0.204 ms，期限 16 ms；實板兩次開機共 120 個答案，每個字都與模型相同（[ADR 0061](docs/adr/0061-one-stop-flow.md)、[收據](evidence/flow-board-20261223T144654Z-523e3cd7/receipt.json)）。訊號是合成的，不是真實軸承資料。
- 線上展示：同一頁可以不經安裝在瀏覽器裡執行（[收據](evidence/k6-studio-site-20261223T150207Z-fa837258/receipt.json)）。owner 已同意公開，2026-12-24 上線：<https://ian684.github.io/fault-v-ecosystem/>，`main` 每次通過測試後自動更新（[公開網址的檢查](evidence/k6-studio-site-20261224T005558Z-5bf55a12/receipt.json)）。

2026-12-23 深夜：又完整掃了一次專案，這次另外從 GitHub 下載一份，當成別人的電腦來測。找到的錯誤都已修正，不改任何驗收列的狀態。

- 只有全新下載時才會出現的錯誤，修好後都加了測試：
  - 輸出資料夾多一層就建不起來，例如說明文件裡的 `os build --output-dir build/faultos`。
  - FaultStudio 的四個完整模型編譯會失敗，因為 `.tooling` 資料夾不存在。現在這個資料夾會跟著倉庫下載，裡面只有一份說明。
  - 電腦上沒有 numpy、onnx 或本機封存資料時，單元測試會直接失敗。現在改成略過，並列出略過幾項。
- 文件：README 重寫成公開倉庫的說明，拿掉只有本機才有的路徑。`LICENSE` 改成純 MIT 全文，原本結尾指向一個不存在的資料夾。
- 授權：[第三方說明](docs/THIRD_PARTY.md)補上 `evidence/` 裡模型權重和資料片段的條款。軸承模型只能非商業使用；1.0 的執行紀錄含兩段很短的真實資料（約 1 秒語音、64 毫秒軸承振動）。
- 最終報告裡兩句過時的「沒有 push」已改正（[核准紀錄](evidence/owner-approval-20261223-rel05-pushed/receipt.json)）。
- 核心程式碼逐檔讀過一次，沒有找到會影響結果的錯誤。沒有逐行讀的：改了就要重新核准的檔案（實板執行程式、綁定的 2.0 編譯器、LAB04 鎖定檔）、測試程式、CSS 和範例；這些只有執行過或用程式掃過。
- 修完後兩台主機各 648 項單元測試、Studio 七組瀏覽器檢查、新種子的編譯器與模擬器隨機測試都通過。清理沒用到的 import 時我多刪了兩個還在用的名稱，測試有抓到，已還原，兩份失敗紀錄保留。
- 提交後再做一份全新副本：README 的指令、單元測試和 FaultStudio 的 10 種編譯都通過。發行預檢（[收據](evidence/k9-release-preflight-20261223T133210Z-cee789e4/receipt.json)）和發行演練也通過，改過的輸入全部被拒絕。
- 沒有再上板：韌體和上板程式都沒有改。
- 最後的發行包重新產生，取代前一份：commit `3dd099f7`，547 個檔案，sha256 `6fce2fc8…`，重建後雜湊相同，解開後逐檔核對（[收據](evidence/k9-local-packaging-20261223T133504Z-ecca6a33/receipt.json)）。之後的提交只改了這份狀態說明，並加上收據。

2026-12-23 晚上：兩個 2.0 目標換成修好的韌體（[ADR 0058](docs/adr/0058-repin-fixed-firmware.md)），不改任何驗收列的狀態。

- 舊韌體在同一個串流超過 2^32 個取樣（16 kHz 約 74 小時）後，部分網路會無聲地分類錯誤。硬體端修好後重新發出兩份目標檔，owner 決定換過去。
- 2.0 的證據全部重跑並通過：RTL 模擬、每個目標 9 個硬體突變、12 份映像的證明、跨過 2^32 的長串流測試（舊韌體在同一個測試會失敗）。
- 上板：k4_75 17/17（[收據](evidence/k7-v2-board-20261223T105430Z-f9d0459b/receipt.json)）、h2t 20/20（[收據](evidence/k8-v2-h2t-board-20261223T105707Z-8e1f482d/receipt.json)），每案兩次開機；重置、鎖、逾時和改過的 bitstream 等控制測試也通過。紀錄已封存，板子已清乾淨。
- 發行流程在新的 commit 重跑通過：兩台主機各 647 項單元測試，並再跑一次 K4_75 實板 17/17（[流程](evidence/k9-release-profile-20261223T111700Z-9ba7eb7e/receipt.json)）。第一次停在驗收表還寫著舊紀錄，更新後重跑，失敗紀錄保留。
- 換韌體的變更由實作者自己驗證，沒有另外的獨立審查。
- owner 為 15 次實板執行重新作見證（[見證](evidence/owner-board-attestation-20261223T113603Z-58fe25c8/receipt.json)），並核准最終報告。當時的發行包從含有這些紀錄的 commit `80065c25` 產生：547 個檔案，sha256 `d9020546…`，重建後雜湊相同（[收據](evidence/k9-local-packaging-20261223T113823Z-35689b5e/receipt.json)）。
- 發行包產生後又完整掃了一次專案，沒有找到需要修改的錯誤：34,323 個證據檔案雜湊與 620 筆引用全部相符；兩台主機各 647 項單元測試、27 個竄改測試、新種子的編譯器與模擬器隨機測試、Studio 2.0 與發行頁面檢查、發行演練都通過；兩個 2.0 目標綁定的檔案和硬體端目前的版本相同。沒有做的：沒有逐行重讀所有程式，也沒有再上板。只看到 21 個沒用到的 import，不影響結果，當時沒有改。

2026-12-23 下午：最後四項 LAB04、INT05、REL03、REL04 改為 PASS。

- **LAB04 正式比較**（[報告](docs/acceptance/LAB04_REPORT.md)，[ADR 0052](docs/adr/0052-lab04-registration.md)）。你先核准登記，才打開測試資料。B3、B4、B5 各跑 30 位病患、4 個格子，共 360 次模擬，全部算對。B10 在 12 組中有 11 組週期比較少，另一組平手。硬體端用自己的參考模型和統計重算，12 組都一致；我把它的稽核程式重跑一次，輸出逐位元組相同（[收據](evidence/lab04-independent-audit-20261223T083209Z-dce02707/receipt.json)）。
- **多做的部分**（[ADR 0057](docs/adr/0057-lab04-own-cores-and-board.md)，不算驗收）：1.0 晶片的三種用法 B0、B1、B2 也跑同樣的格子；六種基準的 720 次執行再到 PYNQ-Z2 上跑一次，每個數值和它的時脈週期都和模擬相同，硬體端的稽核也一致（[實板收據](evidence/lab04-board-20261223T084854Z-57f608fc/receipt.json)）。
- INT05 缺的最後一塊就是這個比較，所以一起通過。
- **REL03、REL04 也改為 PASS**：你看過 20 次實板執行的清單，回答五題、寫了陳述並附上設備紀錄（[見證](evidence/owner-board-attestation-20261223T092551Z-f51bac37/receipt.json)）。發行檢查改判為候選，27 個竄改測試仍然全部被拒絕。原始碼包重建兩次雜湊相同，解開後 552 個檔案逐一核對。
- **發行流程重跑**（REL01）：乾淨 checkout 跑完全部步驟，兩邊各 648 項單元測試，並從 checkout 新跑一次 K4_75 實板，17 個案例各開機兩次，全部通過（[流程](evidence/k9-release-profile-20261223T085908Z-54942077/receipt.json)，[實板](evidence/k7-v2-board-20261223T090306Z-7b387817/receipt.json)）。第一次停在我新加的測試，它在 Linux 的乾淨 checkout 讀不到 Git 歷史；已改正，失敗紀錄保留。

2026-12-23 上午（不改任何驗收列的狀態）：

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
- 硬體端的新消息（用 git 核對過）：韌體的計數限制修好了，兩份 2.0 目標檔在 `ea5d701` 重新發出（韌體 `adf656b`）。當天晚上已換過去，見上面。

2026-12-22（都不改任何驗收列的狀態，細節在封存檔）：

- 八個套件和 `fv.py` 掃描一遍並修正，新增隨機對照測試（[ADR 0049](docs/adr/0049-random-tests-and-package-scan.md)）；發行關卡的每個拒絕條件都有測試，2.0 序列器有了可執行的模型（[ADR 0050](docs/adr/0050-gate-tests-and-sequencer-model.md)）。
- LAB04 心電圖試跑（[ADR 0048](docs/adr/0048-lab04-ecg-pilot.md)），只用開發資料。
- owner 在 2026-12-23 為 20 次實板執行作了見證（[ADR 0047](docs/adr/0047-board-attestation.md)）。設備紀錄只能識別當天那塊板子，過去的執行靠 owner 的陳述。
- 發現硬體端韌體的長時間計數限制，硬體端已在 2026-12-23 修正。

2026-12-21：G10b 上板與重算完成，O07、LAB11 改為 PASS，FINAL_REPORT 經 owner 核准。
