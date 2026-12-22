# Fault-V Ecosystem 開發狀態

最後更新：2026-12-23。舊紀錄原文在 [STATUS_ARCHIVE_2026-12.md](STATUS_ARCHIVE_2026-12.md)；逐項條件、證據與限制以 [ACCEPTANCE.csv](docs/acceptance/ACCEPTANCE.csv) 為準。

## 現在的狀態

- 必驗 80 項：76 PASS、4 PARTIAL。選配 8 項：6 PASS、2 REJECTED_OPTIONAL（O03、O04）。
- 發行預檢：`RELEASE_BLOCKED`，沒有收據錯誤。擋住的是下表四列加實板見證。
- 只在本機開發，沒有 remote，沒有 push、tag 或發布。
- 板子上沒有留下 runner、金鑰或權限，最近一次上板是 2026-12-21（G10b）。

| 還沒完成 | 在等誰 | 等什麼 |
|---|---|---|
| LAB04 外部核心正式比較 | owner | 核准登記。[草稿](docs/adr/0052-lab04-registration.md)寫好了，開頭有中文摘要。核准後這邊跑 360 個 RTL 模擬（約 1.5 小時，不用板子），再由硬體端稽核 |
| INT05 完整研究流程 | 硬體端 | H2C 的 wrapper 簽核、最終凍結與 DSE；外部核心比較另等 LAB04。核心簽核 so3 已由這邊重算過，數字全部相符（[ADR 0053](docs/adr/0053-h2c-core-signoff-audit.md)） |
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
| 晶片設計 | G9 H2 簽核由原始報告重算，屬於佈線結果，沒有晶片 |
| 發行流程 | 乾淨 checkout 重跑、來源封存、SBOM、預檢與竄改測試都有；最後一步已在假設資料上演練 |

各套件的版本與細節在 [FINAL_REPORT.md](FINAL_REPORT.md)，架構在 [ARCHITECTURE.md](ARCHITECTURE.md)。

## 要記得的限制

- 心電圖模型幾乎認不出 HYP：392 個視窗，主模型答對 0 個，對照模型 8 個。整體準確率 67.67% 看不出這個弱點。FINAL_REPORT 沒有寫這點（owner：「先不用」）。
- 語音主模型 INT8 比 FP32 低 3.51 個百分點，超過 2 點的上限。軸承模型對沒看過的軸承泛化不足。
- 實板證據只限實際跑過的目標與設定。預設目標沒有中斷，也沒有憑證輸出。
- 沒有實測能量、第四個資料集、100 MHz 或晶片。H2 只在 TT 簽核，50 MHz 沒達到。
- 中繼的安全審查由 Claude 用自寫測試完成，不是人工審查。新版 agent 還沒在真板上跑過。
- LAB04 試跑（開發資料，不算驗收）：`ecg5_gap` 每次推進 32 個取樣時，B5（CV32E40P 加 Xpulp）和 B10 一樣快，那一格預期不能宣稱贏。B5 在合成估計中也達不到 50 MHz，它的週期數不能直接換算成 50 MHz 的時間。

其他限制見 [LIMITATIONS.md](LIMITATIONS.md)。

## 最近的變更

2026-12-23（都不改任何驗收列的狀態）：

- LAB04 的登記草稿（[ADR 0052](docs/adr/0052-lab04-registration.md)）：4 個格子、3 個外部核心、30 位病患。執行和稽核的程式都用雜湊鎖住，沒有 owner 核准就不會打開測試資料。用調校資料把整個流程預演了兩次，結果相同。
- H2C 核心簽核 so3 的獨立稽核（[ADR 0053](docs/adr/0053-h2c-core-signoff-audit.md)，[收據](evidence/k8-h2c-signoff-audit-20261222T175058Z-5f832206/receipt.json)）：
  - 25 MHz 典型角落：setup +10.663 ns、hold +0.196 ns。九個角落加上 5% 的保守係數都過，最小的 hold 只剩 0.0156 ns。
  - RTL 和簽核網表的 12,565 個比對點全部證明相同。網表跑 4 個語音 hop，我們自己的參考程式算出一樣的 logits 和類別。
  - 面積直接從網表重數。沒有寄生參數的 1,538 個驅動端都沒有接負載，所以沒有藏住的延遲。
  - 層間 DRC 先失敗過（57 個標記）才通過，而且換了新的規則檔。稽核確認是版圖修好了，規則的限制值沒有變。
  - 36 份改過的收據全部被拒絕。這還不是最終凍結，要等 wrapper 簽核。
- `fv v2 prove`（[ADR 0051](docs/adr/0051-proof-for-every-input.md)）：證明一份編譯好的 2.0 映像對**每一種輸入**都和模型一致，不一致時給出真的會出錯的輸入。40 個隨機網路的 137 份映像和 12 份跑過 RTL 的映像都證明成功；故意改壞的沒有一份被誤判為正確（[收據](evidence/prove-v2-20261222T172639Z-f405d3ec/receipt.json)）。

2026-12-22（都不改任何驗收列的狀態）：

- 上一次掃描留下的五項全部完成（[ADR 0050](docs/adr/0050-gate-tests-and-sequencer-model.md)）：
  - 一個指令跑完所有單元測試：`python -B tests/run_unit_tests.py`，Windows 95 秒降到約 17 秒。每個模組在自己的行程裡跑，不會再因為別的模組先跑過才通過。
  - 發行預檢讀檔更快；WSL 名稱可以用 `FAULT_V_WSL` 指定。
  - 發行關卡的每一個拒絕條件都有測試守著：原本 291 個條件裡有 154 個拿掉也沒有測試會發現。補測試時修了兩個漏洞：收據沒有記錄結果、或只在內層記錄失敗時，以前會被放行。
  - `v2_bound` 用執行來審查：`fv v2 sim` 現在可以在電腦上跑編譯好的 2.0 模型，24 筆 RTL 紀錄、4,560 個輸出字全部重現；100 個隨機網路、2,967 個 hop 0 不一致，12 種植入的錯誤全部抓到（[收據](evidence/fuzz-v2-bound-20261222T133843Z-ab70d825/receipt.json)）。
  - `fault_v_job.h` 修正一個缺陷：緩衝區沒有宣告 `volatile` 時，編譯器會沿用 DMA 寫入前讀到的舊值。用到這個驅動的七個 RTL 檢查都重跑通過。
  - 改完後重跑：389 項單元測試在 Windows 和 WSL 都通過（跳過的 8 項 G10b 演練另外單獨跑過），發行預檢的竄改控制全部拒絕（[收據](evidence/k9-release-preflight-20261222T134424Z-289ff488/receipt.json)），八支 Studio 瀏覽器檢查通過。
- 過程中找到並修好：`fv v2 compile` 對 H2T 目標每次都失敗；`board-ingest` 叫人用 `fv v2 sim` 產生期望值，但它以前不接受編譯好的模型。
- 發現硬體端韌體的長時間限制：取樣數用 32 位元計數，連續 2^32 個取樣（16 kHz 約 74 小時）後，`fast_gap` 會無聲地給出錯誤類別，總步幅不是 2 的次方的網路會停在 `BADCMD`；預設的 `state` 搭配 2 的次方步幅不受影響。編譯結果的 `image.json` 會寫明幾個取樣內要重新開始。我們的紀錄最多 4,096 個 hop，都沒有碰到。
- 八個套件和 `fv.py` 全部讀過一遍並修正（[ADR 0049](docs/adr/0049-random-tests-and-package-scan.md)）。主要修正：
  - 編譯器：部分使用串流分類頭的網路無法連結成韌體。
  - 命令列：超過 32 位元的輸入字會被切掉；`contract inspect` 不認得兩個 2.0 目標；壞掉的 JSON 檔會讓程式直接崩潰或只印出一個欄位名稱。
  - Studio：程式當掉或跑不完時只顯示「無法執行」，也看不到編譯器的錯誤訊息；取消 2.0 建置會被記成失敗。
  - FaultSim 快了約 1.5 倍，執行紀錄完全相同。各套件的 README 更新到現況。
- 新增隨機對照測試：編譯器 1,280 個隨機模型、11,520 次輸出比對，0 不一致（[收據](evidence/fuzz-compiler-20261222T083616Z-bb6912b4/receipt.json)、[改完後重跑](evidence/fuzz-compiler-20261222T092951Z-76fb6e76/receipt.json)）；模擬器與 Spike 逐條比對 585 萬條指令，全部相同（[收據](evidence/fuzz-simulator-20261222T092754Z-67ae2142/receipt.json)）。兩支測試都會故意放進 10 種錯誤，全部抓得到。
- LAB04 試跑（[ADR 0048](docs/adr/0048-lab04-ecg-pilot.md)）：兩個心電圖模型在 B3、B4、B5 上模擬 2,688 個 hop，全部正確（[收據](evidence/lab04-ecg-pilot-20261222T081335Z-b7487064/receipt.json)）；三個核心用和模擬相同的參數做了合成（[收據](evidence/lab04-synth-20261222T084021Z-d3a1bc31/receipt.json)）。只用開發資料，沒有打開測試集，沒有登記任何東西。
- 改完後重跑：338 項單元測試通過（26 項跳過，其中 8 項 G10b 演練另外單獨跑過）、Studio 八項瀏覽器檢查、除錯器與模擬器的既有檢查都通過。兩項 Studio 檢查第一次因為三組同時跑而超時，已保留並註明原因，之後單獨重跑通過。
- 實板見證：預檢以前沒有讀見證紀錄的方法，發行會永遠卡住。現在有格式、草稿產生器與檢查程式，漏列的實板執行、改過的檔案、沒有回答的題目都會被擋。owner 已核准格式（[收據](evidence/owner-approval-20261222-attestation-format/receipt.json)），但還沒有正式見證，所以這一項仍然擋著。
- 核准後核對清單，發現少了一次：2026-12-13 的上板因為 `os_seq` 的比對規則寫錯而記為失敗，驗收表改引用它的重新審核，清單就漏掉它。現在會追到重新審核讀過的執行，一共 19 次上板、21 份收據，並加了測試防止再漏。清單也改成列出日期、內容和紀錄上的同意依據。
- owner 同時先對五題都答「是」。原文已保存（[紀錄](evidence/owner-answers-20261222-board-attestation-early/receipt.json)），但當時沒有附設備紀錄、也還沒看過清單，所以不當成正式見證，最後會再問一次。
- 見證清單改完後重跑：322 項單元測試通過（26 項跳過）、發行預檢的竄改控制全部拒絕（[收據](evidence/k9-release-preflight-20261222T074045Z-ee7c6ba4/receipt.json)）、發行進度頁面（[收據](evidence/k6-studio-release-20261222T074045Z-362051a0/receipt.json)）與無障礙檢查（[收據](evidence/k6-studio-a11y-20261222T074045Z-42ef8751/receipt.json)）通過。
- 發行演練：`tests/rehearse_release.py` 在丟棄式複本裡假設四列通過，走完見證、候選判定、打包和從封存檔啟動，再做 9 種竄改，全部退回未通過。這只是測試，不是發行證據。
- 演練時發現規格要求的 `ARCHITECTURE.md` 不存在，封存程式也不會提醒。已補上，現在缺檔會直接報錯。`COMPATIBILITY.md`、`LIMITATIONS.md`、`RELEASE_NOTES.md` 還停在「2.0 等待契約」的舊狀態，一併更新。
- 新版中繼在 Linux（WSL）上完整演練，15 項檢查通過（[收據](evidence/k5-relay-linux-rehearsal-20261222T071954Z-8057efa0/receipt.json)）。Python 版本、PYNQ 映像與 FPGA 都和真板不同，不能取代上板。
- 專案展示頁加入 2.0 實板結果、限制與操作錄影；Studio 加入「發行進度」。數字在瀏覽器裡和原始收據核對過（[收據](evidence/k6-studio-release-20261222T072440Z-ce3f6744/receipt.json)；第一次因錄影寬度標錯而失敗，已保留），兩頁無障礙檢查 0 問題（[收據](evidence/k6-studio-a11y-20261222T072440Z-bd5e1cf6/receipt.json)）。
- 改完後重跑：318 項單元測試通過（26 項跳過，其中 8 項 G10b 演練另外單獨跑過）；發行預檢的竄改控制全部拒絕（[收據](evidence/k9-release-preflight-20261222T072732Z-dc9d5589/receipt.json)）；其餘 Studio 瀏覽器檢查通過，只有編譯器那支沒有重跑。
- 同日稍早：中繼安全審查與修正、共用統計模組、G10b 混淆矩陣、無障礙檢查、操作錄影（細節在封存檔）。

2026-12-21：G10b 上板與重算完成，O07、LAB11 改為 PASS，FINAL_REPORT 經 owner 核准。
