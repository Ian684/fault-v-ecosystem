# STATUS.md 舊內容（到 2026-12-22）

以下是當時 STATUS.md 的原文，沒有改寫。目前狀態看 [STATUS.md](STATUS.md)。各段數字是寫下當天的狀態，可能已經過時。

---

## 2026-12-22 的變更（從 STATUS.md 移來，2026-12-23）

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

---

# Fault-V Ecosystem 開發狀態
2026-12-21 O07（G10b，PTB-XL 心電圖，硬體 ADR-0037）獨立重算：硬體端已做完 SIM，ecosystem 從 720 個原始逐格紀錄（sha256 綁定到硬體 b52a285）自己重算 48 組比值與 CI，全部和硬體摘要一致；G10b-R SUPPORTED（B6/B10 18.69）、G10b-J NOT_SUPPORTED（B7/B10 0.84），不用硬體的 analyze.py（[收據](evidence/k5-g10b-audit-20261221T111136Z-1d95988b/receipt.json)）。第一次以字串排序單位時有一個 CI 端點差 3e-6，改用登記的 ecg_id 順序後一致。準確率也獨立重算（Codex d71acfa，Claude 重跑驗證）：從本機 PTB-XL 1.0.3 重建 fold 10（1,650 筆、1,481 位病人、每個模型 11,550 窗口），用 ecosystem 自己的 INT8 參考（packages/fault-lab/int8_reference.py）推論，flat s1 67.671%、CI [65.61, 69.64]，gap s2 67.766%，混淆矩陣 50 格與 macro-F1 都和硬體一致（[收據](evidence/k5-g10b-accuracy-20261221T123512Z-29503649/receipt.json)）；FP32 只引用。同日上板（owner「同意上板」，ADR 0044 中繼，PYNQ-Z2 K4_50，硬體工具 4bf3529）：G10b-X 2,198 筆、342,888 個 hop、274,750 個完整窗口，類別與 logit 0 個不一致（ecosystem 自己的 PTB-XL 重建與 NumPy oracle）；配對 B10、B7 的實板 L2 與 SIM 逐 hop 相同（各 4,680/4,680），B7/B10 = 0.8407，G10b-J 在實板也是 NOT_SUPPORTED；B6 4,680 個 hop 正確（L2 受主機餵資料限制，不配對）（[上板](evidence/k8-g10b-board-20261221/receipt.json)、[稽核](evidence/k8-g10b-board-audit-20261221T130748Z-0c4e47f1/receipt.json)）。第一次上板用 3fe49b2 的工具時輸出 FIFO 溢位（STAT 0x140，hop 32 一次餵 64 個 hop），已保留，硬體 4bf3529 修正送料節奏後重跑。O07 依 owner 縮減的範圍改為 PASS（owner「改」）。LAB11 也改為 PASS（owner：「審核完可以 pass 就 pass」）：G10b 補收的開銷紀錄由生態系獨立核對，心電圖 720 格與語音補充 15 格每個 hop 都有每 job L1、三個記憶體區的讀寫量與 stack 高峰，報告的 63 個數字重算一致；語音格的 L2 與凍結 G10 逐 hop 相同（[開銷稽核](evidence/k8-lab11-overhead-audit-20261221T141803Z-cf7cb45b/receipt.json)）。必驗現在 76 PASS、4 PARTIAL；FINAL_REPORT 修改已由 owner 核准（「核准」，[核准紀錄](evidence/owner-approval-20261221-rel05-o07-lab11/receipt.json)）。
2026-12-22（owner 要求補做）：中繼與上板腳本的安全審查由 Claude 自己寫測試完成（不是人工獨立審查）。共 7 項發現，都已修正：

- 金鑰不再出現在 agent 的命令列；
- 啟動前先核對 agent.py 的雜湊；
- 工作與回覆的簽章分開；
- 已收到的檔案不可覆寫；
- inbox 有容量上限，同時最多兩個上傳；
- 拒收以點開頭的名稱與 .part 名稱；
- 上傳指令加上引號。

新加 14 項測試，舊版中繼跑這組測試有 9 項失敗或出錯、5 項通過（原本寫 12 項，是把子測試重複算進去，[更正](evidence/k5-relay-security-correction-20261222/NOTE.md)）。G10b 上板腳本唯讀審查，沒有發現問題。新版 agent 還沒上板跑過（[審查](evidence/k5-relay-security-review-20261222/REVIEW.md)）。

Studio 情境 D 新增 G10b 心電圖區塊，數字都來自四份固定的稽核收據，服務端會互相交叉核對，Chromium 自動檢查通過（[收據](evidence/k6-studio-g10b-20261222T062456Z-4b53285a/receipt.json)）。已刪除打包用 clone 與第一次上板的 bundle。

同日先替還卡著的項目把工具準備好（不改任何列的狀態）：
- INT05：簽核稽核改成可以換 profile，等 H2C 簽核凍結就能用同一套檢查重算；用 G9 profile 重跑，和 12-17 的稽核完全相同（[重跑](evidence/k8-g9-signoff-audit-20261222T063625Z-203e1f31/receipt.json)；第一次重跑因窗口格數公式錯而失敗，已保留）。INT05 列記上 G10b 的實板配對進度。
- LAB04：配對稽核架構 `tests/lab04_registered.py`（≥30 單位、失敗留在分母、5% 門檻、bootstrap 與 G10b 相同），登記欄位未填前拒絕執行；11 項測試通過。
- 已問硬體端 H2C PPA 的檔案格式與 LAB04 登記的時程。

同日整理工具、展示與文件（不改任何列的狀態）：
- 測試：`test_os_seq` 偶發失敗是 Windows 還鎖著剛跑完的執行檔，改成每個模型各用一個檔名。
- 中繼：金鑰檔先限制成只有本人可讀，再寫入金鑰；限制失敗就不寫。
- 統計：G10、G10b、LAB04 稽核共用 `packages/fault-lab/paired_stats.py`。用舊收據封存的原始紀錄重算，全部數字一致；兩支實板稽核重跑，除執行編號與程式雜湊外完全相同（[G10](evidence/k8-g10-board-audit-20261222T065048Z-fcc0f95d/receipt.json)、[G10b](evidence/k8-g10b-board-audit-20261222T065201Z-027f1780/receipt.json)）。
- 發行預檢加 `--explain`，列出每個阻擋項在等誰、等什麼。
- Studio 加上 G10b 兩個模型的混淆矩陣（[收據](evidence/k6-studio-g10b-20261222T065511Z-bd3be377/receipt.json)）。**兩個模型幾乎認不出 HYP：392 個窗口，主模型答對 0 個，對照模型答對 8 個。整體準確率 67.67% 看不出這個弱點。**
- 無障礙檢查：兩頁在 1440 與 320 px 寬都沒有問題，15 種故意弄壞的反例全部抓到（[收據](evidence/k6-studio-a11y-20261222T065343Z-f8d7b5a3/receipt.json)）。前三次執行找到的缺口（表格標題、鍵盤無法捲動的表格、手機寬度破版）已修正，紀錄保留。這是自寫規則，不是完整 WCAG 稽核，也沒有用螢幕閱讀器實測。
- 操作錄影：情境 D 16.75 秒，附文字稿（[影片](evidence/k6-studio-recording-20261222T065504Z-bf7b9d0e/scenario-d.webp)）。
- 協作文件：HANDOFF.md 與 CODEX_TASKS.md 只留目前狀態，舊內容原文移到同資料夾的 ARCHIVE 檔。


2026-12-20 [ADR 0046 提案](docs/adr/0046-h2t-spec-differences.md) 逐項核對 H2T §2 第 1–8 項。FaultOS 在切換模型前檢查引擎位址與層表完整性。74 項單元測試及既有 Spike 紀錄重播通過。Claude 合併後在 WSL 重跑 RTL：os_seq 在 k4_75（k7-v2-os-seq-20261220T083346Z-2db1c886）和 h2t（k7-v2-os-seq-20261220T083507Z-2aa6cb7e）都 exit 0、9/9 突變抓到；INT04 在 h2t（k8-v2-int04-20261220T083619Z-fbb79bd4）exit 0、7/7 突變抓到。驗收列不變。同日上板（owner：「直接上版啊」，ADR 0044 中繼，新代理 3bb3b632）：h2t 20/20（k8-v2-h2t-board-20261220T084949Z-7871b5d0）、k4_75 17/17（k7-v2-board-20261220T085233Z-2cad8eb1），新版 HAL 的 os_seq 與 INT04 在實板通過；板子已清除、中繼停止、金鑰刪除（[紀錄](evidence/k8-board-session-20261220b/receipt.json)）。

2026-12-20 中繼輸入處理（ADR 0044，離線驗證）。PUT 上限為 64 MiB，截斷的上傳不會覆寫既有檔案。代理程式遇到格式錯誤的工作會在執行前以狀態碼 2 結束。中繼與發行設定共 20 項測試通過，未上板。

2026-12-20 再次上板（owner 核准：「你自己上板阿」），同樣用 owner 的 root Jupyter 終端加中繼（ADR 0044）。新目標 20 個案例再跑一次，全部 PASS（[收據](evidence/k8-v2-h2t-board-20261220T052907Z-034385cb/receipt.json)）；收據的授權欄位已改寫 ADR 0044，每個案例的清理都記為 ok。中繼修正也在真板上驗證過（[收據](evidence/k8-relay-retry-board-20261220/receipt.json)）：電腦端故意讓結果寫不進去，代理第 4 次重送成功，指令只跑一次；一直寫不進去時，代理試 5 次後以 exit 3 結束並留下訊息。第一次嘗試因為測試腳本的標記用 `curl -T /dev/null`（沒有 Content-Length）而沒移除障礙，結果剛好變成一次放棄案例，也保留。做完後板上的 runner、bitstream、收據資料夾和安裝資料夾都已移除，中繼停止、金鑰刪除，收據封存在 E:\Codex\board-archive-20261220-relay。安全審查仍然沒有：Codex 兩次都拒絕（一次是對抗測試，一次是改成一般的無效輸入單元測試），沒有寫任何測試（[紀錄](evidence/k5-codex-security-attempt-20261220/receipt.json)）。

2026-12-20 中繼修正（離線驗證）。板上代理只重送已簽署的結果，最多嘗試五次。主機按個案記錄清理結果，保留原始錯誤，並依傳輸方式記載授權。ADR 0043 已標明舊候選流程。13 項單元測試及 H2T、REL01 離線演練通過，未連板，未變更已核准的 runner 或既有收據。

FINAL_REPORT 已由 owner 於 2026-12-20 核准（原話「核准 FINAL_REPORT」，[核准紀錄](evidence/owner-approval-20261220-rel05-int04-rel01/receipt.json)）。重跑發行預檢時發現 REL01 的證據欄還列著 12-10 兩次失敗的執行（exit 1），預檢因此回報 FAILED_RECEIPT；這兩筆改記在限制說明，收據本身保留，現在只剩 LAB04、LAB11、INT05、REL03、REL04 和實板見證。Codex 對 runner 548b17b7 和上板中繼做了一次唯讀審查（[審查](evidence/k5-codex-review-20261220-runner-relay/REVIEW.md)）：沒有高風險問題，有 2 個中等問題（結果回傳失敗時板上代理會直接結束；清理失敗會蓋掉原本的錯誤）和 1 個低風險問題（中繼模式的授權文字仍寫 ADR 0043 的密碼流程）。Codex 沒有做安全審查，所以這不算安全簽核。

上板完成（2026-12-19）。新目標 fv2-pynq-h2t-k4_62 的 20 個案例在真板上全部通過，每個案例開機兩次，包含 INT04 和 O02，之後把它設成可用（ACTIVE，ADR 0045），預設目標仍是 k4_75。INT04 改為 PASS：兩個 AI 模型共用序列器，加上一個非 AI 工作，在真板上交錯跑和單獨跑的每一筆輸出都逐位元相同；模型 B 出錯時只重啟自己的 ring。REL01 改為 PASS：從乾淨 checkout 重跑整套 profile，其中包含 k4_75 真板 17 個案例。這次上板改用 owner 開的 root Jupyter 終端（ADR 0044），沒有裝 SSH 金鑰，也沒有加 sudo 規則；做完後板上的 runner、bitstream 和收據資料夾都已移除，收據封存在 E:\Codex\board-archive-20261219-relay。途中失敗的嘗試都保留在 evidence。驗收數字 75 PASS／5 PARTIAL；FINAL_REPORT 的修改稿要等 owner 核准。

INT04 和 O02 已在新目標 fv2-pynq-h2t-k4_62 的 RTL 上做到可以上板（2026-12-19，ADR 0043）。INT04：關鍵字模型 kws10_gap 和軸承模型 pu3_gap 放在同一塊記憶體、共用一個序列器，FaultOS 每次換模型時用 H2T-4 的暫存器存下、裝回狀態，旁邊再跑一個非 AI 工作。兩次開機中，兩個模型交錯跑的每一筆輸出都和各自單獨跑的參考逐位元相同；模型 B 出錯後只重啟自己的 ring，模型 A 不受影響；7 個「存回少做一步」的突變全被抓到。O02：搶占式排程改走板子的載入器和輸出串流，結果、輪轉順序和每次中斷的位置都對，兩個負控制被抓到。上板準備：20 個上板案例的離線演練全過，上板腳本已備好，你只要輸入板子密碼。板上執行程式已改成認得兩個目標（owner 2026-12-19 核准）。INT04 仍是 PARTIAL（條件要真板），驗收數字不變（73／7）。

第二個 2.0 目標 fv2-pynq-h2t-k4_62 已進 staging 並完成模組 RTL 移植（2026-12-19，ADR 0041、0042）。描述檔 24 項獨立檢查全過；SDK、OS、NN/CC、序列器 OS、除錯在新目標 RTL 都通過，9 個 RTL 突變全部被抓到；同一批腳本在預設目標 k4_75 重跑也全過。新目標還不是 ACTIVE，要 owner 配合上板一次。這個版本已含 H2T-4 的狀態存回暫存器，INT04 可以在它上面先做 RTL。驗收數字不變（73／7）。

LAB10 與選配 O02 改為 PASS（2026-12-18，E 列 73 PASS／7 PARTIAL）。由 Codex 實作，我重跑過後才併入。LAB10：用自己寫的整數推論重算 G10 封存的 B8/B9 模擬紀錄，53,136 個 hop 的憑證判定全部一致；再用 SEQ_CERT=1 的 RTL 在 Verilator 新跑 14 個登記格，1,564 次區間掃描一致；10 種攻擊控制（過期 epoch、錯 round、偽造邊界與判定、平手、溢位等）都被拒（ADR 0037）。範圍只限 CERT 模擬，上板目標仍沒有憑證路徑，提早中止也沒測到。O02：在 H2T-1 RTL 模擬上用 CLINT 計時中斷做三個不讓出的工作輪轉，結果等於主機參考，兩個負控制被抓到（ADR 0039）；上板目標仍沒有中斷。trace v1 和 Spike 逐筆比對 12 個程式一致，misa 和重置後 MTIP 兩處列為給硬體端的發現（ADR 0040）。LAB04 仍 PARTIAL：凍結的 G10 登記把外部 core 限在 6／9 個單位，重跑也湊不到 30 個，要新登記加上板（ADR 0038）。FINAL_REPORT 已更新為 73／7，owner 當天核准（evidence/owner-approval-20261218-rel05-lab10-o02）。

LAB12 改為 PASS（2026-12-17，E 列 72 PASS／8 PARTIAL）。H2 的身分、面積、25 MHz STA、LVS、能耗和完整 DSE 歷史都已在這裡從原始資料重算。DSE 歷史表和原始 OpenROAD 紀錄核對：第一次跑找到 2 處不符。k5 的「2,226」之後其實還跑到 2,144 和 3,981，是硬體端筆記寫錯，已在 dd950df 更正。另一處「1,483」是我的稽核漏讀了被中斷那一輪的進行中數字，不是硬體端的錯。改正稽核後對 dd950df 重跑，24 項全部一致（ADR 0036）。限制照舊：只在 TT 簽核、50 MHz 沒達到、沒有實體晶片。FINAL_REPORT 已更新為 72／8，owner 當天核准（evidence/owner-approval-20261217-rel05-lab12）。

O06 串流 head 已在固定版本的 v1 RTL 上驗證：4 個模型、每個 2 次開機，logits 和類別都與凍結 oracle 一致，堆疊最高 336／368 位元組。

G9 五項（E41–E45）都已在這裡獨立重算。硬體端（ce62832）結案為「通過，但有書面記錄的不足」。E44：8 個布局試驗的繞線溢出直接從原始 OpenROAD 紀錄讀，H1 和 H2 都選到「溢出為 0 的最小晶粒」，兩邊設定只差幾何和路徑。E45：SRAM 功耗從 liberty 自己算（每顆 1.398566 mW × 18 = 25.17 mW，佔工作時 42.18 mW 的 60%），每次推論 35.32 µJ，閘級模擬 24/24 字和 RTL 相同，用工作負載活動率重跑的電遷移是上限的 20.24%、IR 壓降 0.612 mV；9 個負控制都被拒絕（ADR 0035）。E41 和 E43 見 ADR 0033。仍有的不足：只在 TT 簽核（SS 在 25 MHz 不過）、50 MHz 沒達到、沒有實體晶片。INT05、REL03 仍為部分通過，原因已不在 G9：INT05 缺完整 DSE／PPA 與外部 core 比較，REL03 要等其他列。

O01 的精確週期模式擴大到 21 個已知套件：原本 5 個推導用套件，加上 16 個在 v1 RTL 上逐筆 0 誤差的保留驗證套件（ADR 0034）。REL01 的發行流程已能從乾淨 checkout 跑新的實板並離線重審，目前只做離線驗證，等 owner 配合上板。

2026-12-17 發行流程加入 `--board`。離線測試用封存資料模擬 17 個案例，包含 FaultOS 定序器，並核對兩份收據的雜湊。這次沒有連線上板，REL01 維持 PARTIAL。仍需由 owner 安裝指定版本的執行程式和新金鑰，從乾淨的 checkout 完整跑一次，再撤除權限。[測試紀錄](evidence/k9-rel01-offline-20261217/receipt.json) · [操作步驟](docs/RUNBOOK.md)

發行預檢的 H2 身分改由 owner 決定（2026-12-17）：核心 H2 就是 2.0 H2 so2 簽核（ADR 0032）。預檢只有在鎖檔、決策紀錄、通過的 G9 稽核收據與 GDS／網表雜湊全部對上時才放行這一項，6 種竄改都會被擋下。當時擋住發行的是 9 項部分通過與實板見證（LAB12 之後改為 PASS，剩 8 項）。

2026-12-17 已重算 H2 的 G9 so2 佈線報告。25 MHz 下，三組 RC 條件共 6,000 條路徑，最小 setup 與 hold 裕量分別為 +8.399、+0.137 ns。11 個大型檔案的雜湊都相符。這是佈線結果，尚無晶片實測。H1 比對、平均電遷移、布局試驗與功耗分析仍未完成，LAB12、INT05、REL03 維持 PARTIAL。發行預檢另發現 CC08 引用先前失敗的實板收據，仍須複核。[稽核收據](evidence/k8-g9-signoff-audit-20261216T235315Z-82294870/receipt.json) · [ADR 0031](docs/adr/0031-g9-signoff-audit.md)

2026-12-13 第四次實板（PYNQ-Z2，K4_75）：16 個標準案例再次全數通過，FaultOS 2.0 sequencer HAL（含初始化檢查）首次上板，兩次開機的 35 個字與獨立參考完全相同。第一次執行時 HAL 案例只因沿用舊韌體的 PSTAT=1 規則而判失敗（這個韌體不寫 PSTAT），修正後重跑通過，兩份紀錄都保留。離線重審全部通過。 [實板收據](evidence/k7-v2-board-20261213T132314Z-d81702d1/receipt.json) · [HAL 重跑](evidence/k7-v2-board-20261213T132744Z-404e3776/receipt.json) · [重審](evidence/k7-v2-board-reaudit-20261213T132923Z-82c887cc/receipt.json)

FaultSim 新增 `--cycles accurate`。O01 只涵蓋五個固定的 v1 ASIC 韌體套件，從首次取指被接受算到最後一條指令退休。每個套件在 RTL 開機兩次，23,150 個退休時間點和 22 個 GPIO 區間都相差 0 週期。其他支援的套件只列估計值，DMA 仲裁不在範圍內。[比對表](evidence/o01-compare-20261213-02/comparison.csv) · [ADR 0030](docs/adr/0030-v1-retirement-cycles.md)

FaultCC 的 v1 原生模型可加上 `--stream-head`，逐幀計算最後一層，預設輸出維持不變。四個模型的活化緩衝區峰值各減少 49.32% 至 71.26%。主機測試的原始分數與分類都符合獨立參考結果。O06 只計算產生的 C 程式所宣告的緩衝區，未量測週期或實板用量。[測試紀錄](evidence/o06-20261213T125405Z-9b6ebe95/receipt.json)

FaultCC 已支援一維逐通道卷積（O05）。三個小模型在 FaultSim 的 INT8 輸出和 INT32 分數都與 NumPy 一致，其中一個也通過兩次 v1 RTL 開機。四個主模型重新編譯後，套件內容和記憶體配置都沒變。新功能只接受固定格式，每個輸入通道對應一個輸出通道。[驗證紀錄](evidence/o05-depthwise-20261213T125723Z-c7e262f2/receipt.json)

選配項目 O02、O03 依規格拒絕：釘選的 v1 與 2.0 RTL 都沒有中斷、trap CSR、MRET 或除錯模組（原始碼稽核），FaultOS 維持協作式，除錯維持 FaultSim（SIM_ONLY）。O08 以既有的 v1 使用者韌體實板紀錄通過。

FaultOS 2.0 的 sequencer 初始化會在寫入前檢查整份設定。Windows 主機測試確認無效設定不會寫入 MMIO，四個封存模型及 OS03 的寫入順序與資料均未變。釘選 2.0 RTL 上兩次開機也通過：四種錯誤清單在初始化前就被拒絕，原本的輸出與 9 個 HAL 變異檢查不變（[RTL 收據](evidence/k7-v2-os-seq-20261213T121106Z-4cd8e260/receipt.json)）。[主機測試紀錄](evidence/k7-os-seq-guard-host-20261213/receipt.json)

FaultCC 2.0 會拒絕超出固定版 sequencer 8 位元欄位的 frame 大小、卷積 stride 或 flat head 的 `hop/S`，也會拒絕卷積 ring 位移未對齊 4 位元組的模型。Windows 單元測試共 113 項，跳過 12 項，其餘通過。4 個既有模型共 12 個案例，lowering 產生的 JSON 都與封存檔逐位元組相同。 [ADR 0023](docs/adr/0023-v2-module-port.md)

乾淨 checkout 發行流程（2026-12-13，c87da79）：Windows 與 Linux 各 150 項測試、情境 A RTL、四個網路封裝、FaultOS、INT07 負控制、發行預檢（314 份收據）、六份 K4 實板紀錄重審全部通過；新增的第 7 步讓 G8 K4_75 與 G10 K4_50 兩份 2.0 實板紀錄稽核在乾淨 checkout 重跑，結果和封存收據相同。REL01 仍是 PARTIAL，缺新的 2.0 實板端到端執行。 [收據](evidence/k9-release-profile-20261212T172100Z-4b0ac580/receipt.json)

FaultStudio 情境 D 也顯示 G10 實板重算（各組 hop 全部正確、實板 L2 與 SIM 相同、B7/B10 比值與 R03），改過的實板收據或 audit.json 都會被拒絕。 [瀏覽器收據](evidence/k6-studio-g10-20261212T171923Z-41396cbc/receipt.json)

G10 實板量測（2026-12-12，硬體 76ef32f，owner 在 PYNQ-Z2 以 K4_50、50 MHz 執行主語音格 30 個單元）：我沒有用硬體端的 verifier，自己從原始收據重算。B10、B7、B6 各 13,312 個 hop 的 logits 與分類，全部和生態系從 held-out WAV 重建的 NumPy oracle 一致，每段的 CRC、字數、開機與時間戳順序也都檢查過。B10 與 B7 的實板 L2 和凍結 SIM 逐 hop 完全相同（各 13,312 個）。B7/B10 中位數 1.0961，95% 信賴區間 1.0930 至 1.1007，和硬體端完全一致，所以 R03 在實板上仍不支持。B6 的 L2 受 host 餵資料限制，依登錄只算正確性。15 個稽核變異全部被抓到。 [收據](evidence/k8-g10-board-audit-20261212T145559Z-e9875c7f/receipt.json) · [變異](evidence/k8-g10-board-audit-mutants-20261212/receipt.json)

G10 正式基準（2026-12-12，硬體 20e361e，原始紀錄已在 3b8adbd 以原始位元組進版控）：我沒有用硬體端的 analyze.py，自己從 1,992 筆原始紀錄重算。每筆都比對 pin 住的 hash，並封存一份在 [收據](evidence/k5-g10-audit-20261212T062506Z-794d17ec/receipt.json)。137 格配對中位數和 bootstrap 信賴區間完全一致（另 41 格沒有資料），R01–R05 判定相同：R01、R05 成立；R02、R03、R04 不成立。Codex（gpt-6.2-sol，AI 工具）獨立審查（[REVIEW](evidence/k5-g10-review-codex-20261212/REVIEW.md)）建議 LAB04、LAB11、INT05 都維持 PARTIAL，我同意：外部 core 的比較只有 6 或 9 個單位，而且和 B10 的量測邊界不同；登錄要求的 L1、各區域流量、stack 高水位紀錄不在 G10 的資料裡；H2 PPA 仍未完成。G10 已完成主語音格的實板量測及獨立重算，實板證據限於該格。三列的限制欄已照審查意見改寫。

H2T 模型已對齊規格 v0.3（硬體 7923f5b，2026-12-12，Codex 在 codex/h2t-v03 實作、我檢查後合入）：mtimecmp 重設為 0（重設後 MTIP=1）、menvcfg/menvcfgh 讀 0、PLIC pending 跟著 level、trap_cause 除錯輸出、停機模式下所有存取與 H2 位元相同、只從 IMEM 取指令。14 個變異都被測試抓到；Spike 對拍重跑仍通過（k2-h2t-spike-20261212T064721Z-a1411c92）。v0.3 本身 §6.1 表格仍寫 mtimecmp 重設為全 1，與 §6.2 矛盾，已回報硬體端。

FaultStudio 情境 D 顯示 G10 SIM 與主語音格實板的獨立重算。Chromium 已核對兩者顯示的數值，並確認改過的輸入會被拒絕。[瀏覽器收據](evidence/k6-studio-g10-20261212T171923Z-41396cbc/receipt.json) INT05 仍是 PARTIAL，還缺正式外部比較、H2 PPA 及主語音格以外的實板證據。選配 O04 標為 REJECTED_OPTIONAL：硬體 G0（ADR-0007）判定 H-P 不成立，G10 登錄 R07 未採用。

H2T 模型的 PLIC 中斷來源已接上裝置（規格 v0.3.1，硬體 f8e4b24；Codex 在 codex/h2t-irq 實作，我檢查後合入）：sequencer done/bus_err 旗標與 0x410 清除、UART RX/TX idle、GPIO 變化旗標，停機模式仍走 H2 匯流排。36 個變異都被測試抓到；Spike 對拍重跑通過（k2-h2t-spike-20261212T065847Z-748b9b3d）。串流來源 3、4 規格留給 H2T-3，目前只能從外部 hook 給值；這幾處規格沒寫清楚的地方已回報硬體端。

H2T SDK HAL 雛形（2026-12-12，Codex gpt-6.2-sol 在 codex/h2t-hal 分支實作，經我檢查後合入）：`packages/fault-sdk/h2t/` 的 crt0 與 HAL（trap 進入、MSI/MTI/MEI 分派、CLINT、PLIC、U 模式與 syscall）。6 個編譯後在 H2T 模型上執行的測試涵蓋計時器、軟體中斷、PLIC claim/complete、U 模式 syscall、非法指令 trap，以及預設照 H2 停機。只是模擬雛形，不是驗收證據。見 [ADR 0027](docs/adr/0027-h2t-hal-prototype.md)。

第二次整體複審（cec1354..175b0dd，[REVIEW](evidence/k5-rel02-delta2-review-20261212/REVIEW.md)）：沒有 high，2 個 medium 已修。M1（release-check 控制收據規則可被繞過）由 Codex 修改並經我檢查；M2（主機金鑰釘選的時間說得太早）已改正 ADR 0024、SDK07 與本頁。low 項中 L1、L2（FINAL_REPORT 以外）、L4、L5、L6、L7、L9 已處理；L3 與 L2 在 FINAL_REPORT 的部分要等 owner 再核准；L8 已在 runner 原始碼修正（0bb81f54）。鎖檔移到 root 擁有、權限為 0700 的 `/run/fv2-board`。Ubuntu-D 的 16 項 runner 測試全數通過。實板仍待 owner 安裝這個版本。

H2T 功能模型（2026-12-12，pre-silicon 準備，不改任何 target 或驗收列）：`packages/fault-sim/h2t.py` 依硬體端 H2T 規格 v0.2.1（f384000，草案，尚無 RTL）實作 M/U、CSR、例外與 mret、mfvhalt、wfi、CLINT、PLIC、PMP、除法。mfvhalt=1 時全部 H2 ISA 案例與 H2 模型逐筆相同；另有 18 個定向測試。和 Spike 5d6a5a45 對拍：422,096 筆退休（U 模式 58,927）、39,020 次 trap、128,706 個 CSR 值全部一致（[收據](evidence/k2-h2t-spike-20261212T060536Z-be8e11c1/receipt.json)）；7 個故意改壞的模型都被抓到（[變異](evidence/k2-h2t-mutations-20261212/receipt.json)）。中斷時序、cycle/time/mip、規格與 Spike 合法但不同的 WARL 選擇、fence.i 不在對拍範圍，只由單元測試涵蓋。過程中回報給硬體端的三點（halt 時 fault_addr、PLIC claim 看 threshold、PMP R=0/W=1）已收進規格 v0.2.1。見 [ADR 0026](docs/adr/0026-h2t-functional-model.md)。

INT07 與 SDK07 改為 PASS（2026-12-11，E 列 71 PASS / 9 PARTIAL）。第三次上板（owner 安裝改版 runner 3c6af13f）跑了：16 個案例再次全過；bitstream 不符時 runner 在燒錄前拒絕；reset 邊界控制（讀 10 個 hop、韌體已寫 13 個，重置後下一次開機仍從 hop 0 開始且等於獨立參考）；鎖被佔用時拒絕（exit 2、不產生收據）；超過 120 秒期限停止（exit 1），每個控制之後的一般執行都通過；之後的控制執行與清除都用釘選的主機金鑰。第一次控制執行因為判斷寫錯而失敗，保留為證據。獨立審查兩輪（[審查](evidence/k5-int07-sdk07-review-20261211/REVIEW.md)）。SDK07 依審查要求在清除完成後才改 PASS：agent 金鑰已撤（登入被拒）、上傳資料夾已刪，sudo 規則與 runner 由 owner 刪除（owner 確認，agent 無法讀回；[清除紀錄](evidence/k9-v2-board-cleanup-20261211/receipt.json)）。release-check 新增 2.0 實板控制收據的規則，2026-12-12 依複審 M1 收緊：收據要明寫 `kind: control`，runner 雜湊必須在已審查名單內，必須帶 hardware_commit 與 contract_sha256，每個控制有自己的原始 JSONL（含 PL identity，或燒錄前拒絕時只有 begin/end），並且每個控制都要有通過的後續執行；既有的兩份控制收據以確切 sha256 列為舊版例外。五種偽造收據都有單元測試會被拒。FINAL_REPORT 已更新，owner 再核准（原話「我核准」，[核准紀錄](evidence/owner-approval-20261211-rel05-int07-sdk07/receipt.json)）。

OS03 改為 PASS（2026-12-11，E 列 69 PASS / 11 PARTIAL）。FaultOS 新增 2.0 定序器的 job HAL（`packages/fault-os/fault_os_seq.c`）：一個 FaultOS 任務把 pu3_flat 的每個 hop 當成定序器工作送出，旁邊有搶用者任務和非 AI 任務。兩次 RTL 開機的輸出逐字等於獨立參考（stream_v2，EPOCH 後串流重來），所有權、ticket、sticky error、stale epoch、drain、取消檢查都通過，九個 HAL mutant 都被抓到（[收據](evidence/k7-v2-os-seq-20261210T155836Z-b7997d68/receipt.json)）。獨立審查做了兩輪（[審查](evidence/k5-os03-review-20261210/REVIEW.md)）：第一輪抓到三個中等問題（取消結果誤判、外部 EPOCH 讓 HAL 卡住、HAL 取消從沒真的中止硬體），已修正；失敗的 run 都保留。限制：只在 RTL；這個目標上 CPU 存取 DMEM 時會等定序器做完，所以從任務發出的取消無法中止正在跑的工作，只能標記並 drain。INT04 仍是 PARTIAL：定序器一次只放得下一個模型的設定和 ring，2.0 上無法同時串流兩個模型。FINAL_REPORT 已更新為 OS03 PASS 的版本，owner 再核准（原話「我核准」，[核准紀錄](evidence/owner-approval-20261211-rel05-os03/receipt.json)）。REL03 preflight（[收據](evidence/k9-release-preflight-20261210T160213Z-d8722825/receipt.json)，25 個控制都拒絕）與 REL01 release profile（58afda7 乾淨 checkout，Windows、Linux 各 82 個測試，[收據](evidence/k9-release-profile-20261210T160308Z-b283ea4f/receipt.json)）都在最新版重跑通過；兩列仍是 PARTIAL（2.0 實板 E2E、實板 attestation、H2）。

REL02 改為 PASS：增量複審（兩個 review branch，第 5 部分 f6a7c80）中等以上的發現都已修正並複驗，owner 核准（原話「都核准」，[核准紀錄](evidence/owner-approval-20261210-rel02-final/receipt.json)）；四個低嚴重度項目仍列在複審文件中。E 列 68 PASS / 12 PARTIAL。

REL05 改為 PASS：owner 重新核准目前的 FINAL_REPORT（原話「核准」，[核准紀錄](evidence/owner-approval-20261210-rel05-reapproval/receipt.json)）。E 列 67 PASS / 13 PARTIAL。

LAB06 改為 PASS（E 列 66 PASS / 14 PARTIAL）。獨立審查（[收據](evidence/k5-lab06-v2-scope-review-20261210T143851Z-ae2309c0/receipt.json)，以 Yosys + ABC 重現所有封存結果）的結論是「有限度支持」：2.0 的形式證明涵蓋 ring checker（W=6、8 窮舉）與 dot engine（36 週期 BMC、縮小實例），定序器 FSM 本身沒有形式性質，只有模擬；實板用 W=16，證明的輸入範圍是軟體義務，RTL 不檢查。這些都寫進 LAB06 的限制。

REL02 增量複審第 4 部分的發現已處理（2026-12-10）。複審者認為 OS03 不該是 PASS（2.0 的重置測試用的是綁定的 NN 韌體，不是 FaultOS），已改回 PARTIAL；E 列現在 65 PASS / 15 PARTIAL。其他修正：NN 的 RTL 重跑保留並雜湊每個案例的載入清單與輸入串流，重稽核要求實板 bundle 同時等於 RTL 雜湊與實板紀錄；主張索引只接受符合 run schema 的 run；啟用依據的收據以雜湊釘住；Studio 先重新驗證鎖檔再顯示狀態；裝置端 runner 先把 SoC 拉回 reset 再清理；v1 release profile 在 5e21990 乾淨 checkout 通過（[收據](evidence/k9-release-profile-20261210T144608Z-31f8cef3/receipt.json)）。

第一類與第二類待辦處理完（2026-12-10）。改為 PASS：DBG05（`fv debug board-profile-v2` 與 Studio `/api/v2-profile`，每次開機每個 hop 的 OUT_TS 週期，pu3_gap 實板與 RTL 一致）、UI04 與 INT08（`fv v2 board-prepare`／`board-ingest`，Studio 編譯產生的 bundle 與實板跑的 bundle 位元組相同，並匯入封存的實板 JSONL）、INT02、INT03（2.0 閉環）、LAB09（781 個證據 run 的 schema 普查，不改任何舊收據，[收據](evidence/k5-run-census-20261210T143733Z-407c48d1/receipt.json)）。仍為 PARTIAL：INT04（2.0 沒有 v1 job HAL，FaultOS 聯合 AI 工作負載無法在 2.0 跑）、INT07（2.0 實板負控制需要新的上板授權）、LAB06（2.0 定序器證明範圍的獨立審查進行中）。REL05 依增量複審 D7 改回 PARTIAL，等 owner 重新核准目前的 FINAL_REPORT。

REL02 增量複審 D1–D4 已修正（39b0da0）：裝置端 runner 只從固定的 root 資料夾讀檔、不跟隨連結、單次有界讀取；稽核把每份實板 JSONL 綁定到 bundle 雜湊、模式、開機與計數器。兩份實板收據都通過嚴格離線重稽核，6 個竄改控制都被擋下（[收據](evidence/k7-v2-board-reaudit-20261210T142304Z-2b881a48/receipt.json)）。修正過程發現 `fv v2 compile` 原本省略 IMEM 尾端的零並在 Windows 寫 CRLF，因此 CC08 先前「逐字相同」的說法不精確；現在 12 個 NN 案例的載入清單與實板映像位元組相同。之後任何上板都要安裝新版 runner（新的固定路徑）。

INT06 改為 PASS。owner 在對話中見證 G8 實板執行（2026-12-05）是在本人的 PYNQ-Z2 上跑的，並提供該板的裝置紀錄（主機名、eth0 MAC、SD 卡 CID、kernel，截圖保留）；裝置紀錄只識別現在的板子，與 12-05 執行的連結依據是 owner 聲明。E 列目前 60 PASS / 20 PARTIAL。 [見證紀錄](evidence/owner-witness-20261210-int06-g8/receipt.json)

owner 核准 REL02 與 REL05（原話「REL02核准」「REL05核准」，[核准紀錄](evidence/owner-approval-20261210-rel02-rel05/receipt.json)）。核准時 FINAL_REPORT 仍是啟用前的版本，已依矩陣與 ADR 更新為現況，兩個版本都封存在核准紀錄中。REL05 改為 PASS。REL02 由 NOT_RUN 改為 PARTIAL：獨立審核與修正複驗都已核准，但審核之後新增的 2.0 實板與啟用結果還沒經過獨立複審。E 列目前 59 PASS / 21 PARTIAL / 0 NOT_RUN。

2.0 目標 `fv2-pynq-k4_75` 已啟用為 `ACTIVE`（ADR 0025，owner 選擇啟用）。鎖檔記錄啟用依據，`fv` 每次使用都會重新核對所列的實板與 RTL 收據是否存在、通過，且屬於這個目標；`fv v2` 不再需要 `--allow-staged-target`，尚未啟用的目標仍會被拒絕（有單元測試）。啟用後在 ACTIVE 下再跑一次完整實板，16/16 通過，收據標為 BOARD_MEASURED，claim 索引新增 V2-BOARD；第一次實板收據的證據等級寫成索引不接受的 `BOARD`，保留不改。除錯與 Studio 都改為不帶旗標執行並重新驗證。NN06、CC08、INT01 改為 PASS，E 列目前 58 PASS / 21 PARTIAL / 1 NOT_RUN。 [實板收據](evidence/k7-v2-board-20261210T115444Z-447ef5c5/receipt.json) · [Studio](evidence/k6-studio-v2-20261210T115830Z-affa4532/receipt.json) · [ADR 0025](docs/adr/0025-v2-target-activation.md)

2.0 首次實板通過（ADR 0024，由 agent 依 owner 授權操作）。在 PYNQ-Z2 的鎖定目標 `fv2-pynq-k4_75`（PL 76.9 MHz，ID/CAND/PARAMS 核對）上，以 RTL 驗證過的載入清單各跑兩次開機，16 組全部通過：SDK 使用者 C 與 Python 整數 oracle 及 CRC 相同；12 組模型每個 hop 都與重新計算的 stream_v2 參考相同；3 組 FaultOS 的標記相同且以狀態 1 停機。稽核以 7 個竄改過的 JSONL 做負控制，全部被拒絕。SDK08 改為 PASS；NN06、CC08、INT01 只剩目標啟用（ACTIVE）未做。板子時鐘停在 2026-09-24，收據同時記錄主機 UTC。 [實板收據](evidence/k7-v2-board-20261210T114342Z-2d1e9a06/receipt.json) · [稽核負控制](evidence/k7-v2-board-audit-controls-20261210T114717Z-3753a6bf/receipt.json)

FaultStudio 加入 2.0 路徑。新面板經雜湊核對 2.0 RTL 收據後，把目標標成 `APPROVED_STAGED`，證據等級標成 SIM，實板標成 NOT_RUN。建置選單新增兩個 2.0 項目，都經 `--allow-staged-target` 執行：Zmmul 使用者 C 在 FaultSim 的輸出雜湊等於 RTL 驗證過的 oracle；pu3_gap 模型的降階結果與 IMEM 等於 RTL 驗證過的版本，並與另一次 CLI 編譯的載入清單相同。Chromium 也驗證了 6 種拒絕。第一次瀏覽器執行因工作紀錄欄位衝突而失敗，紀錄保留。owner 授權由 agent 操作 2.0 上板（ADR 0024）。板端 runner 已寫好並上傳到板子的使用者目錄，但 sudo 需要密碼，必須等 owner 以 root 安裝 runner 並加上一行限定的 sudoers 規則。 [瀏覽器收據](evidence/k6-studio-v2-20261210T112443Z-f513e109/receipt.json) · [ADR 0024](docs/adr/0024-v2-board-runs-by-agent.md)

2.0 模組移植完成模擬層驗證，目標仍是 `APPROVED_STAGED`，`fv v2` 指令必須加 `--allow-staged-target` 才會執行（ADR 0023）。SDK 以 rv32i_zmmul 建置使用者 C 程式，在 FaultSim 與 2.0 RTL（取自 manifest 綁定的 36 個原始檔，經板子的 AXI 載入器、兩次開機）都與獨立整數 oracle 相同。四個 Scenario B 的 ONNX 模型經 FaultCC 降階到綁定的 fv2c 與 fw2，12 組模型、韌體變體與輸入組合在 RTL 上每個 hop 都與依數值契約另寫的參考相同，包含 FAST_GAP、串流中途重設 epoch（附負控制）、B6 全量重算與滿幅輸入。FaultOS 不改程式碼直接以 2.0 SDK 建置，兩種排程與負面測試在 FaultSim 與 RTL 都通過；v1 的 DMA/DOT4 job HAL 在 2.0 沒有對應引擎，建置時即被拒絕。2.0 除錯有 9 個情境與 5 個拒絕控制。認證輸出（B8/B9）因鎖定的 PARAMS 中 SEQ_CERT=0 而拒絕，B7 因 `fv2_b7.c` 未被綁定而拒絕。採納目標的證據範圍：9 個 RTL 突變全部被抓到（第一次研究在 ±60 輸入下漏掉 clamp 突變，紀錄保留，加入滿幅輸入後抓到），claim 索引新增 2.0 目標連結檢查，並發現兩份收據缺目標識別而補跑。實板仍需 owner 操作與逐次授權。 [NN](evidence/k7-v2-nn-20261210T102409Z-03684fef/receipt.json) · [SDK](evidence/k7-v2-sdk-20261210T100039Z-d0888f1b/receipt.json) · [OS](evidence/k7-v2-os-20261210T101504Z-d1e484bb/receipt.json) · [Debug](evidence/k7-v2-debug-20261210T101850Z-915cbc92/receipt.json)

經 owner 授權下載固定 digest 的 LibreLane 映像，原版天線測試在原本的布局下不修改地執行並通過，原版 10 個測試檔、123 項全部跑過。生態系原始碼改採與硬體倉庫相同的 MIT 授權。授權的適用範圍記錄在 ADR 0021。 [執行紀錄](evidence/v1-original-tests-20261210T081148Z-153ff2fc/receipt.json)

在 `7d2f77b` 的乾淨 checkout 跑完 v1 發布流程：Windows 與 Linux 主機測試、情境 A 的 RTL，以及情境 B、C 的公開建置，產出的位元組都和先前驗證過的版本相同（REL01，仍缺 2.0 與實板）。第一次執行發現新增的單元測試在 Windows 除錯環境缺 numpy，已修正，失敗紀錄保留。FINAL_REPORT 已重寫為技術草稿，REL05 改為 PARTIAL，等待 owner 審核。 [發布流程](evidence/k9-release-profile-20261210T073816Z-a31ce015/receipt.json)

UI01、CC02、LAB03 已通過。Studio 可用 `--workspace` 指定許可的資料夾，從選定資料夾建置使用者的 C 檔並在 FaultSim 執行，結果與 CLI 相同，11 種不安全或未列出的請求都被拒絕。FaultCC 三個 graph pass 逐一做前後驗證，62 個已知錯誤版本全部被抓到；過程中發現 onnx 1.20.1 參考實作在 QLinearMatMul 超出範圍時會繞回而非飽和。原版 commit 的 10 個測試檔中，9 個在 Linux 實際執行，122 項全過；另一個是需要外部映像的 ASIC 佈線腳本，標為僅歷史紀錄。新的 RTL 重跑重現了原版的 5.20 倍。

UI05 已通過。新增公開的 `fv os build`，FaultStudio 可從乾淨工作區建置情境 C 的 FaultOS 多任務韌體並在 FaultSim 執行，另一次 CLI 建置得到相同的韌體與執行結果。瀏覽器重跑時發現 Studio 的語音完整模型原本產生未通過驗證的 scalar 套件，已改用 packed，兩個完整模型的 Studio 套件現與通過 RTL 的版本逐位元組相同。單次 Chromium 執行涵蓋 13 組案例。 [瀏覽器收據](evidence/k6-studio-compiler-20261210T042342Z-24de65de/receipt.json)

LAB02 已通過。FaultLab 依凍結數值契約另寫獨立的 INT8 與 FP32 推論，跑完語音 4,074 段與 Paderborn 每模型 59,136 個測試視窗。四個模型的混淆矩陣、準確率、F1、FP32 結果與信賴區間都與硬體端公布值完全相同，兩組錯誤模型對照均無法重現。原有的語音 INT8 落差與軸承泛化不足維持不變。 [測試集重跑](evidence/k2-lab-test-reference-20261210T041302Z-9b5a5d88/receipt.json)

CC04 已通過。四個凍結模型都用公開的 `fv cc compile` 命令產生韌體，每個都通過 FaultSim 與兩次 Verilator 開機，logits 和分類均符合獨立 ONNX 參考。部署清單另記錄每種點積寬度實際使用 DOT4 或純量的路徑，重新編譯的四份韌體與 RTL 驗證過的版本逐位元組相同。packed 仍是整份韌體共用的開關，尚未做到逐呼叫點選擇。 [四模型稽核](evidence/k8-scenario-b-audit-20261210T035958Z-8e1892f5/receipt.json) · [kernel 路徑](evidence/k3-cc-applied-kernels-20261210T040055Z-01714da7/receipt.json)

CC05 已通過。語音、軸承兩個領域的四個凍結模型都完成 FaultSim 和 RTL。另以完整的 Paderborn GAP 模型修改合法權重與輸出形狀，重新編譯後各通過 FaultSim 與兩次 RTL 開機，全部 logits 均符合獨立 ONNX 參考。 [變體驗證](evidence/k3-cc-changed-model-20261207T132101Z-83dbff4e/receipt.json)

UI03 已通過。FaultStudio 可執行 FaultSim、檢查斷點與暫存器、重播 RTL 波形，也能從六份 RTL 排程紀錄顯示 18 筆任務等待統計。 [瀏覽器收據](evidence/k6-studio-demo-20261207T131602Z-c4b0534f/receipt.json)

UI06 已通過。FaultStudio 的本機執行要求本次服務的權杖，Chromium 實測拒絕 22 組無效請求，也重跑編譯、取消、逾時和工具缺失流程。 [瀏覽器負測試](evidence/k6-studio-demo-20261207T131227Z-e983b2ae/receipt.json)

UI02 已通過。FaultStudio 可由情境 A 的 C 原始檔觸發 SDK 建置，並匯出 C、ELF、map 與 FVP。Chromium 核對檔案雜湊，且 FVP 與乾淨 checkout 的重跑一致。 [瀏覽器收據](evidence/k6-studio-compiler-20261207T130510Z-a7ecfdb7/receipt.json)

CC03 已通過。四個凍結模型都完成 v1 套件分區核對及兩次 RTL 堆疊量測，峰值為 288–368 bytes，保留區為 1,024 bytes。情境 A 也在乾淨 checkout 重跑，Windows 與 WSL 各通過 32 項主機測試，兩份建置各通過兩次 RTL 開機。 [記憶體收據](evidence/k3-cc-linked-memory-20261207T125904Z-8368b125/receipt.json) · [乾淨重跑](evidence/k9-scenario-a-repro-20261207T125818Z-201008fc/receipt.json)

公開 FaultCC 命令產出的 Paderborn GAP 韌體已通過 FaultSim 與兩次 Verilator 開機。三個 logits 和分類均符合凍結參考，兩次堆疊峰值皆為 368 bytes。 [RTL 收據](evidence/k8-scenario-b-gpio-20261207T124347Z-8447eeda/receipt.json)

FaultStudio 已能從瀏覽器編譯兩個釘選的完整 ONNX 模型。Chromium 核對兩份韌體雜湊與部署清單，並重跑取消、逾時和工具缺失等流程。 [本機瀏覽器收據](evidence/k6-studio-compiler-20261207T125208Z-ed25b515/receipt.json)

從凍結語音及軸承 ONNX 產出 v1 SDK 套件的命令已可使用。`fv cc explain` 核對同一份套件與附件，並拒絕被竄改的 UART 資料。 [FaultCC 驗證](docs/acceptance/K3_REPORT.md)

四個凍結模型的 ONNX 參考輸出、環形緩衝區及權重配置均完成核對。Paderborn 平坦與 GAP 模型各通過兩次新 RTL 啟動，在 1,024 bytes 的保留區內分別量到 288 與 336 bytes 的堆疊峰值。分類頭移除無用節點的前後 IR 通過 25 筆獨立比對，兩種韌體各跑兩次 RTL。 [FaultCC 驗證](docs/acceptance/K3_REPORT.md)

FaultCC 可在產出 C 前檢查 v1 目標容量。兩個凍結串流模型的環形緩衝區、暫存權重與 DMEM 最低用量皆已獨立核對。語音 flat 模型的內嵌版本超出 DMEM，嚴格模式拒絕並未產出 C。CC03 仍需完整連結後的配置與堆疊證據。 [容量驗證](evidence/k8-scenario-b-onnx-20261207T122754Z-3138f944/receipt.json)

另從情境 B 的兩份實際韌體套件確認連結後的 IMEM、DMEM 及保留堆疊邊界。預留堆疊後，語音與軸承的靜態 DMEM 餘裕分別是 2,944 與 14,124 bytes。這兩份 RTL 紀錄未收集堆疊高水位。 [連結配置核對](evidence/k3-cc-linked-memory-20261207T123039Z-ac9997d1/receipt.json)

FaultCC 的 CC01 已通過。ONNX opset 13 分類頭與固定三層 Conv1D 匯入均重新驗證。凍結語音與軸承模型的輸出符合 ONNX 參考，兩個模型都拒絕外部資料、超大張量、錯誤型別、截短資料、重複張量和動態輸入。 [完整模型收據](evidence/k8-scenario-b-onnx-20261207T122233Z-462bcac8/receipt.json)

FaultNN 的 NN04 已通過。v1 ASIC 的 DMA 暫存與點積在兩次 RTL 開機均得到相同的輸出和交易序列。規劃器仍依現有 scalar／packed 實測選擇，DMA 保留手動使用。 [DMA 驗收](evidence/k2-nn-v1-20261207T121257Z-379c21fa/receipt.json)

結案條件為原規範的 80 項必驗全部通過。FaultNN 的 NN01 已通過主機 UBSan 與獨立整數比對。新版範例在兩次 v1 ASIC RTL 啟動均與 FaultSim 一致。 [張量 API 驗收](evidence/k2-nn-scalar-20261207T120546Z-44feeae2/receipt.json) · [RTL 收據](evidence/k2-nn-v1-20261207T120544Z-75c51056/receipt.json)

FaultDebug 的 DBG04 已通過。五份釘選 v1 RTL 紀錄共十次開機，均由獨立程式核對 CPI、DOT4 管線占用、DMA／DOT4 流量及各自的量測區間。 [驗收矩陣](docs/acceptance/ACCEPTANCE.csv)

FaultNN 的 NN02 已通過。凍結語音與軸承 flat 模型經公開 C API 核對最後一層卷積、隱藏層、全部 logits 和類別，UBSan 的算子測試另核對 512,883 個輸出值。 [完整模型](evidence/k3-cc-native-20261207T114719Z-8d8de9c9/receipt.json) · [算子](evidence/k2-nn-scalar-20261207T114813Z-6d78908e/receipt.json)

FaultOS 的 OS06 已補齊三種 v1 負載的工程比較。兩種策略均完成相同工作，報告核對吞吐量、邏輯等待分位數與記憶體開銷。正式研究比較的樣本門檻另行保留。 [量測報告](evidence/k4-os-policy-20261207T115256Z-301608d5/receipt.json)

2026-12-07。K0、K1 已完成，K2 至 K6 進行中。成果、測試收據與展示素材留在 `E:\Codex\fault-v-ecosystem`。指定 GitHub 名稱仍為 `Ian684/fault-v-ecosystem`。

- Fault-V 1.0 依 `78ac5dafed39086dcfbdd36641ed08dff7d4b1d8` 維護分離的 ASIC UART 與 FPGA 固定 ROM 契約。K1 的 SDK→FaultSim→ASIC SoC RTL 路徑與 B0–B2 回歸已重跑，B4／B5 真 RTL 起跑測試已通過。
- 194 組 CPU 定向案例在 ASIC／FPGA 凍結 RTL 均通過，比對提交、寫入與終止欄位。釘選的 Spike 標準指令差分比對 104,995 筆有效退休，零差異。
- 十份不同 SDK 韌體通過模擬及追蹤重播，七個範例有 RTL 執行收據。新 .fvp 驗證、可回復 CPU snapshot、模擬步數界線及 raw trace 保留。原版 UART boot 重跑通過 CRC、timeout、frame error、reset 等案例。
- 224 支不同程式經 UART 載入釘選的 ASIC RTL，與 FaultSim 比對 29,222 筆退休紀錄和 2,908 筆 DMA／DOT4 請求，結果一致。另有 12 支定向程式驗證忙碌期間的暫存器和緩衝區存取，以及兩個引擎在傳輸中重設後的復原。
- FaultNN 已實作可攜式 INT8 算子、固定形狀 MatMul、INT32 向量操作和因果串流 Conv1D。UBSan 下與獨立 Python 整數參考比對 24,007 個案例、498,597 個輸出，結果一致。新版 RV32I 範例在釘選的 ASIC RTL 上通過兩次 UART 啟動。
- FaultSDK 的 12 個 v1 自訂指令 wrapper 已在釘選的 ASIC RTL 上驗證。DOT、Dense、Conv1D 各量測 3 種 shape。packed 版在 8 種 shape 較快，長度 3 的 DOT 採 scalar。規劃器對缺實測的 shape 回退到 scalar。
- FaultSDK 的 DMA／DOT4 介面已驗證提交、輪詢、清除、重疊錯誤和忙碌回覆。ASIC RTL 上各引擎在一次輪詢逾時後，繼續執行原作業至完成。
- FaultCC 已能匯入 ONNX opset 13 的整數分類輸出層、產生型別化 IR 和 C。語音與 Paderborn 的實際凍結權重已產出兩份不同韌體套件，通過 FaultSim 與 ASIC RTL 的 ONNX 參考值比對。完整網路編譯仍在開發。
- FaultCC 依張量生命週期重用工作區。三個圖都用相同輸入比較兩種配置，RTL 輸出皆一致。最深堆疊寫入從 336→320、448→320、240→208 bytes。前兩組 RTL 週期相同，第三組每筆少 65 cycles。
- FaultCC 新增受限的對稱 INT8 重新量化。131 組輸入與 ONNX 參考實作一致。正負半值和 INT8 上下限飽和各有定向案例，經 FaultSim 與 v1 ASIC RTL 的兩次 UART 開機驗證。 [ONNX 比對](evidence/k3-cc-quant-20261204T092712Z-b18b3ceb/receipt.json) · [半值 RTL 收據](evidence/k3-cc-v1-20261204T092333Z-cbf284e1/receipt.json) · [飽和 RTL 收據](evidence/k3-cc-v1-20261204T092720Z-c17a93ef/receipt.json)
- 語音與 Paderborn 共四個凍結模型的匯出檔均與 manifest 雜湊一致。16 個重新量化尺度皆超出目前 ONNX 子集可精確表達的範圍。完整模型編譯需保留原始乘數、位移與 Fault-V 捨入規則。 [凍結尺度核對](evidence/k3-native-quant-20261204T092942Z-0acecd27/receipt.json)
- FaultCC 原生編譯已涵蓋四個凍結的三層 Conv1D 網路。主機 C 在實際 tune 訊號的 16 次執行中，三層環形緩衝區中的 11,520 個值、logits 和類別都與獨立參考一致。Paderborn 的環形工作區為 616 bytes，語音為 864 bytes。 [主機驗證](evidence/k3-cc-native-20261204T094530Z-81baa670/receipt.json)
- Paderborn GAP 完整網路通過 FaultSim 與釘選 v1 ASIC RTL 的兩次 UART 開機，三筆 logits 與類別全數吻合。兩次推論各為 9,733,378 cycles。對同一筆輸入，首次開機的運算區間由 28,923,072 降至 9,733,378 cycles。另三個嵌入 tune 輸入的 v1 應用因 IMEM 或 DMEM 容量超限而未進入 RTL。 [RTL 比對](evidence/k3-cc-native-v1-20261204T094743Z-c9345544/receipt.json) · [首次開機比較](evidence/k3-cc-native-timing-20261204T094803Z-9e0a97ad/receipt.json) · [容量紀錄](docs/adr/0012-native-causal-conv1d-lowering.md)
- FaultOS 的兩種協作排程策略各通過兩次 v1 RTL 開機，每次驗證 1,152 次任務切換，以及 FIFO、工作區邊界和舊 handle。DMA／DOT4 管理器也通過兩次 UART 開機，驗證交易順序、取消後排空、只取一次完成結果及重設後拒絕舊票號。 [Round robin](evidence/k4-os-v1-20261204T095316Z-fc5a7415/receipt.json) · [Priority aging](evidence/k4-os-v1-20261204T095410Z-833d33f2/receipt.json) · [工作所有權](evidence/k4-os-v1-20261204T095750Z-6e811524/receipt.json)
- FaultOS 的兩個小型分類器由語音與軸承的訓練集實際訓練。v1 RTL 兩次開機均完成各自的單獨推論與各 128 次交錯推論，同時執行 1,024 次非 AI 派發。每次開機的 692 筆 DOT4 作業均與獨立參考相符。 [訓練收據](evidence/k4-os-model-fit-20261204T100125Z-30784f6b/receipt.json) · [整合韌體](evidence/k4-os-v1-20261204T100346Z-5c0809f7/receipt.json)
- FaultOS 在三組語音／軸承混合負載配對量測兩種排程策略。Round robin 三組各少 34,221、21,995、25,011 cycles，因此沿用作預設。此收據涵蓋聯合推論總週期，個別任務等待分位數仍待量測。 [配對量測](evidence/k4-os-policy-20261204T101744Z-964cd9ce/receipt.json)
- FaultDebug 通過 23 組正向操作腳本、7 組拒絕案例、10 份韌體重播和 6 組首分歧案例。VCD 驗證涵蓋不同時基、X／Z 及一份真 v1 RTL 波形。Profiler 已核對七份真 RTL 紀錄的交易量和可用的量測區間。 [操作驗證](evidence/k5-debug-20261204T101305Z-0f0947e7/receipt.json) · [重播與分歧](evidence/k5-debug-trace-20261204T102105Z-f46b6a18/receipt.json) · [波形](evidence/k5-debug-vcd-20261204T102105Z-27ed8677/receipt.json) · [Profiler](evidence/k5-debug-profile-20261204T102015Z-c6780755/receipt.json)
- FaultStudio 本機展示頁與波形工作台可離線開啟。操作動畫使用實際 RTL 波形。連上本機服務可重新執行 FaultDebug 驗證與 FaultSim 韌體，並查閱原始收據。Edge 桌面、手機、離線、真 API 與 11 項拒絕案例均已驗證。 [專案展示](packages/fault-studio/dist/showcase.html) · [操作動畫](packages/fault-studio/dist/index.html) · [瀏覽器驗證](evidence/k6-studio-demo-20261204T103507Z-bf7e79f8/receipt.json)

- FaultStudio 可從本機瀏覽器編譯兩個釘選的 ONNX 分類頭，下載 C、ELF、map、FVP，並用 FaultDebug 對同一份韌體讀取暫存器與 SRAM、停在 `main` 和單步。Edge 已核對語音 22 項及軸承 8 項輸出、CLI 一致性、取消後重新編譯、真正的逾時與工具缺失。任務報表使用已記錄的 v1 RTL，PPA 面板標為歷史報告。 [瀏覽器收據](evidence/k6-studio-compiler-20261204T114552Z-201a2b5d/receipt.json)
- FaultLab 的公平性檢查拒絕 14 組不一致資料。兩次配對 RTL 開機的樣本數不足，量測維持 `LIMITED`。H0/H1 核對了 180 個比較欄位、DRC／LVS 報告來源與四組歷史功耗估計，拒絕 21 組破壞資料。 [配對檢查](evidence/k5-bench-validation-20261204T111802Z-0db3cc88/receipt.json) · [PPA](evidence/k5-ppa-audit-20261204T113153Z-45eb6eb0/receipt.json)
- FaultSim 的八項算術突變全部被有明確預期值的定向探針抓到。Release Checker 已能核對釘選規格、接受矩陣和收據，並拒絕八項缺件或篡改測試。早期發行預檢仍缺 2.0 硬體契約。現行 2.0 契約已啟用，發行檢查仍回傳 `RELEASE_BLOCKED`，待補項目為 9 列 PARTIAL、實板見證與 H2 識別證據。 [突變收據](evidence/k5-sim-mutations-20261204T112903Z-26f64390/receipt.json) · [早期發行預檢](evidence/k9-release-preflight-20261204T113306Z-d0ad293a/receipt.json) · [發行檢查](evidence/k9-release-profile-20261212T172100Z-4b0ac580/release-check.stdout)
- B3 的兩組全重算 RTL 重跑皆完成 16／16 視窗，與原始紀錄前八個視窗的週期一致。相同分類頭韌體也在 B4 PicoRV32 與 B5 CV32E40P 通過語音 22 項與軸承 8 項輸出檢查，兩顆核心均完成同一 FPGA 型號的獨立合成。完整模型的外部核心正式比較仍待驗收。 [共同 RTL、B3 重跑與 FPGA 合成](docs/acceptance/K5_REPORT.md)

- FaultLab 已合成三組 PicoRV32 設定，Pareto 判定通過 144 組獨立對照。兩次實際逾時約 1.2 秒，各自保留失敗收據。FaultStudio 可核對同一批合成結果。 [設計探索](evidence/k5-sweep-validation-20261204T115706Z-3fc48091/receipt.json) · [瀏覽器收據](evidence/k6-studio-compiler-20261204T115855Z-42b392ae/receipt.json)
- 新增八項 CPU、DMA 與編譯器突變測試。Yosys 對釘選 v1 暫存器檔執行六項五步證明，涵蓋兩個讀取埠、x0 與三個一般暫存器，並重現可達的寫入後讀取及突變反例。 [形式收據](evidence/k5-regfile-formal-20261204T115738Z-3ba545bc/receipt.json)

- 四項已有原始收據的工程結果可用證據索引重驗。索引拒絕七項範圍、失敗執行或雜湊錯誤，相關工作也已核對九個第一手來源。 [證據索引](docs/research/CLAIMS.csv) · [相關工作](docs/research/RELATED_WORK.md)

- 整合情境 A 的新 C 程式已打包並完成 FaultSim 重播、FaultDebug 斷點與兩次 v1 UART RTL 開機。兩筆 DMA 搬移、兩道 DOT4、GPIO 14 與 UART A 均與預期一致。 [情境 A](docs/acceptance/K8_REPORT.md)

- 修正 GNU 工具鏈的隨機物件檔名進入 ELF。乾淨 checkout 已重現相同的 ROM、FVP 和 UART 封包，工作區與乾淨 checkout 都各跑兩次 RTL 開機。Windows 和 WSL Ubuntu 各通過 29 項主機測試。 [重現收據](evidence/k9-scenario-a-repro-20261204T121244Z-fcdff729/receipt.json)

- 情境 B 的語音 flat 與 Paderborn GAP 均使用凍結的完整模型與各一筆 tune 輸入。ONNX、FaultSim 和每個模型兩次 v1 RTL 開機的全部 logits 一致。 [情境 B](evidence/k8-scenario-b-audit-20261207T033622Z-0be05637/receipt.json)
- 情境 C 的兩次 v1 RTL 開機各核對 256 筆交錯分類與 1,024 次非 AI 排程，復原路徑另外跑了兩次。情境 D 已核對 B3 的逐窗結果和既有設計探索。 [情境 C](evidence/k8-scenario-c-audit-20261204T125335Z-43cc6499/receipt.json) · [情境 D](docs/acceptance/K8_REPORT.md)

- 共享 PYNQ-Z2 K4_75 實測紀錄已做獨立重算。核對 12,000 個不同的留出視窗及 1,801.8 秒長跑，全部 logits 與分類一致。長跑共有 1,420,000 次推論，其中 1,408,000 次為重播。 [板端獨立核對](evidence/k8-g8-board-audit-20261207T035848Z-d94c4f0d/receipt.json)

80 項必驗目前 **71 項 PASS、9 項 PARTIAL、0 項 NOT_RUN**。8 項選配中，O04 為 REJECTED_OPTIONAL，其餘 7 項為 NOT_RUN。2026-12-10 的矩陣紀錄為 54 項 PASS、22 項 PARTIAL、4 項 NOT_RUN，8 項選配均為 NOT_RUN。當時 REL02 獨立審核後 INT06 降為 PARTIAL，2.0 契約 staging 後 CT08 通過。K2 仍有完整算子支援矩陣、SDK/runtime 和共同 benchmark 驗收，K3 至 K6 已有 v1 RTL、工具或介面驗證成果。

語音與 Paderborn 均已凍結模型和資料切分。Codex 核對兩份凍結各 13 個檔案，以及說話者與軸承分組。Paderborn 的 1,280 筆錄音均在新版載入器的長度範圍內。正式測試 flat INT8 為 54.52%，GAP 為 46.47%，六顆留出軸承的信賴區間很寬，泛化仍不足。CWRU 供 pilot 與工程回歸。

語音一次性測試已完成。獨立核對混淆矩陣後，flat INT8 為 65.66%，較 FP32 下降 3.51 個百分點，未達 2 個百分點的上限。GAP QAT INT8 為 64.65%，增加 1.89 個百分點。ADR 0007 的 flat QAT 候選已完成六個 epoch，3,703 段 tune 的 INT8 準確率從原版 66.73% 升到 71.43%，候選 FP32 為 70.16%。保留原凍結與正式測試結果。新候選尚待共同審查。

2.0 硬體契約與實板交接、H2、四個完整 E2E、正式 Release Checker、FINAL_REPORT 與最終展示仍列入原驗收範圍。K8 實板階段需要 PYNQ-Z2。

FaultOS 已在 v1 RTL 比對三種工作負載與兩種排程。每組兩次開機，各任務 p95 等候和觀測最大值均為兩次其他任務的派發。FaultStudio 可核對並顯示 G8 封存收據。 [排程證據](evidence/k4-os-wait-audit-20261207T042106Z-1ff9407c/receipt.json) · [瀏覽器驗證](evidence/k6-studio-demo-20261207T042045Z-74e25f73/receipt.json)

- FaultOS 的 52 項定向檢查已通過原生 C、FaultSim 和兩種策略各兩次 v1 RTL 開機。本機來源封存與 SBOM 重建的 SHA-256 均一致。 [輪詢](evidence/k4-os-v1-20261207T042830Z-846436c0/receipt.json) · [優先權老化](evidence/k4-os-v1-20261207T042916Z-74392695/receipt.json) · [封存重現](evidence/k9-local-packaging-20261207T043035Z-e11abdb8/receipt.json)

- FaultSDK 與 FaultStudio 已串接情境 A 的離線 UART 封裝與收據核對。封包與原始 RTL 輸入逐位元組相同，兩次 XSim 開機皆逐筆重算。固定 ROM 目標會拒絕封包。 [SDK 驗證](evidence/k6-sdk-transport-20261207T043510Z-aedec6bd/receipt.json) · [介面驗證](evidence/k6-studio-demo-20261207T043624Z-b0b522f7/receipt.json)

- FaultDebug 在 v1 執行時植入五種錯誤，逐一核對第一筆分歧與前序紀錄，DBG03 已通過。FaultStudio 能重算兩種排程的 L2 工程比較。H2 工作快照的末輪標記已獨立清點。 [除錯證據](evidence/k5-debug-execution-20261207T052221Z-dd2a8114/receipt.json) · [展示驗證](evidence/k6-studio-demo-20261207T052126Z-5e0a98ee/receipt.json) · [H2 快照](evidence/k5-h2-marker-audit-20261207T052321Z-f664b551/receipt.json)

- FaultCC 已保存 192 份不同的 ONNX 測試圖。24 份合法圖的 192 個輸入逐筆符合獨立 ONNX interpreter，168 份不合法圖均被拒絕，CC06 已通過。 [編譯器驗證收據](evidence/k3-cc-import-20261207T052507Z-cabaf9f1/receipt.json)

- FaultNN 在 UBSan 下完成 25,507 個案例及 512,883 次獨立整數比較，全數一致，NN03 通過。FaultDebug 首次從同一段 GPIO 量測區間核對 CPI 與 DOT4 發送週期。 [FaultNN](evidence/k2-nn-scalar-20261207T052816Z-4da701e0/receipt.json) · [FaultDebug](evidence/k5-debug-cpi-20261207T053011Z-21d59195/receipt.json)

- FaultSDK 已重打包並重播十個不同 ELF，並核對兩個完整 ONNX 模型的韌體套件、ROM、區段與各兩次 RTL 開機收據，SDK03 通過。 [SDK 套件驗證](evidence/k2-replay-20261207T053143Z-46d05b99/receipt.json)

- SDK02 通過。新增 SDK 啟動測試，驗證 RV32I 的五個軟體算術輔助函式，FaultSim 重播及兩次 XSim 開機皆通過。 [SDK 啟動驗證](evidence/k8-scenario-a-v1-20261207T053257Z-b079ef51/receipt.json)

- FaultOS 在兩次 v1 XSim 開機都觀測到 DMA 單次輪詢逾時。取消後以原工作編號回收完成結果，逐筆核對 256 個資料字。 [逾時與復原收據](evidence/k4-os-v1-20261207T053451Z-25a12cd0/receipt.json)

- FaultOS 的兩次 XSim 開機均觀測到 DMA 與 DOT4 的硬體資源衝突。錯誤回報一次，目的地資料保持原值，清除後重新提交成功。OS05 通過。 [衝突與復原](evidence/k4-os-v1-20261207T053735Z-5cd36a6c/receipt.json)

- 以本機提交 `1758be8` 做乾淨 checkout 重驗。Windows 和 WSL Ubuntu 各通過 30 項測試，兩份 checkout 各兩次 XSim 開機，ROM、FVP、UART 封包與結果相符。同一提交的 247 檔來源 ZIP 兩次重建逐位元組相同。 [重現收據](evidence/k9-scenario-a-repro-20261207T054149Z-da90cbfd/receipt.json) · [封存收據](evidence/k9-local-packaging-20261207T054215Z-dd2cc5e9/receipt.json)

- FaultDebug 完成五種工作負載、十次 XSim 開機的同區間 CPI 與 DOT4 發送核對。128 字探索測試保留失敗紀錄，另完成 224 字測試。 [計數核對](docs/acceptance/K5_REPORT.md)

- 五種 v1 XSim 工作負載、共十次開機已重測 DOT4 管線佔用。每個量測區間四筆發送對應十二個佔用週期，與三階段管線的獨立計數一致。 [計數收據](evidence/k5-debug-cpi-20261207T054819Z-c025c1d9/receipt.json)

- 情境 A 的 SDK 映像已通過 K4 AXI 載入器的兩次 XSim 開機。比對過的 bitstream、HWH 與 SDK 映像已包成本機交接 ZIP。板端 IP 有回應，尚待核准本次實板載入。 [驗證](evidence/k8-k4-sdk-boot-20261207T060253Z-448148d7/receipt.json)

情境 A 的 SDK 韌體已在實體 PYNQ-Z2 上成功開機兩次。K4_75 實測 76.923077 MHz，兩次均為 halt cause 9 和 PSTAT 1。板端日期與主機有偏差，原始時間戳已保留。 [實板收據](evidence/k8-k4-physical-a-20261207T060841Z-cb5c3eb0/receipt.json)

情境 A 的遙測韌體完成兩次 PYNQ-Z2 開機。兩個 DMA 資料字、DOT4 分數 14、DMA 完成數 2、四筆時間戳及 CRC 與 XSim 一致。 [實板收據](evidence/k8-k4-physical-a-20261207T061638Z-3625f0ff/receipt.json)

- FaultStudio 已串接情境 A 實板原始 FIFO 紀錄。Chromium 驗證兩次開機的資料字、時戳和 CRC 顯示，並確認寫入請求會被拒絕。 [介面收據](evidence/k6-studio-demo-20261207T062137Z-97af5fb7/receipt.json)

- 情境 B 的凍結 Paderborn GAP 模型在 K4 FIFO RTL 的兩次開機均核對完整輸出，對應實板包已備妥。 [軸承模型](evidence/k8-k4-sdk-boot-20261207T062608Z-93459e5f/receipt.json)

- 情境 B 的 Paderborn GAP 實板測試通過兩次。每次消耗 791 個輸入字，三個 logits、分類、CRC 均符合參考結果。 [實板收據](evidence/k8-k4-physical-b-20261207T063350Z-0b2fc460/receipt.json)

情境 B 的語音與軸承完整模型各完成兩次 K4 RTL 開機、兩次 PYNQ-Z2 實板開機，兩邊 logits、分類、FIFO 輸入數與 CRC 一致。 [語音實板](evidence/k8-k4-physical-b-20261207T063605Z-1ae4f8dd/receipt.json)

- FaultStudio 已串接情境 B 的兩份實板收據。Chromium 驗證模型名稱、帶符號 logits、CRC 與讀取端點。 [瀏覽器證據](evidence/k6-studio-demo-20261207T064339Z-a8df2d1d/receipt.json)

情境 C 在 K4_75 實板成功開機兩次。每次先跑 8 筆語音、12 筆軸承的單模型推論，再跑兩種模型各 128 筆交錯推論與 1,024 次非 AI 派發。FIFO 計數與 CRC 均獨立核對。 [實板收據](evidence/k8-k4-physical-c-20261207T064515Z-7c1e97df/receipt.json)

情境 C 的獨立故障復原韌體在兩次實板開機捕捉到 DMA 與 DOT4 資源衝突，核對錯誤只交付一次，且重送得到預期 DOT4 結果。 [實板收據](evidence/k8-k4-physical-c-20261207T064802Z-21ba805b/receipt.json)

- FaultStudio 已通過情境 C 瀏覽器驗證，直接核對正常排程與衝突復原的原始實板輸出。 [Chromium 收據](evidence/k6-studio-demo-20261207T065014Z-ebb46663/receipt.json)

- FaultLab 以獨立枚舉核對 G6 兩種憑證方案，每種 2,125,764 次縮小域檢查的計數皆與原始 RTL 一致。兩份 RTL 突變紀錄均發現分歧。 [核對收據](evidence/k5-g6-domain-audit-20261207T065151Z-f7a5f990/receipt.json)

情境 D 的 G7 FPGA 設計探索已獨立重算。13 個候選中有 9 個在原比較條件下有效，語音估算延遲與 LUT 數的 Pareto 前緣為 C01、C02、C06。 [收據](evidence/k8-g7-dse-audit-20261207T090349Z-628db0de/receipt.json)

- G6 語音 tune 的 RTL 原始週期已重算。每種憑證方案各有 68 筆 class-only 觀測，均無提前退出。G6 各策略使用不同視窗。G10 SIM 已完成主語音格的 B6–B10 正式配對消融，生態系已獨立重算。 [G6 收據](evidence/k8-g6-policy-audit-20261207T090757Z-cf0975cf/receipt.json) · [G10 收據](evidence/k5-g10-audit-20261212T062506Z-794d17ec/receipt.json)
- FaultStudio 已加入情境 D 面板。Chromium 核對 G6 週期及 G7 FPGA 前緣，後端另以三份篡改副本驗證拒絕路徑。 [瀏覽器收據](evidence/k6-studio-demo-20261207T103123Z-eff86fe6/receipt.json) · [拒絕收據](evidence/k8-studio-d-negative-20261207T103144Z-ea60db51/receipt.json)
- 本機重新取得 G3 全 21 組可達性見證，並從 VCD 核對重設後第 7–14 步的退休資料。四組乘法正確性證明仍未定論。 [波形核對](evidence/k5-rvfi-waveform-audit-20261207T104400Z/receipt.json)
- FaultDebug 與 Studio 可離線分析既有 K4_75 FIFO，情境 A 兩次開機的首末時戳差均為 38 ticks。實板單步停用，CPI 與 MAC 使用率維持未知。 [CLI 核對](evidence/k8-debug-board-profile-20261207T104823Z-879e7474/receipt.json) · [瀏覽器核對](evidence/k6-studio-demo-20261207T104736Z-0da5ee63/receipt.json)

## 2026-12-10 REL02 獨立審核修正

獨立工作階段在本機分支 `review/rel02-2026-12`（fa9191c，未合併）審核 dc5cc84：無 critical、1 high、15 medium。修正如下：

- R1（high）：INT07 負控制的步數上限仍是舊值 1,000,001，改為 2,000,001 後重跑通過（k8-negative-20261210T092057Z-1def68fb）。
- R2：k1-sdk 收據引用的 8 KB `xsim.mem` 改為納入版本控制；release-check 遇到缺少的原始檔時回報 MISSING_RAW_EVIDENCE blocker，不再中止。
- R3：K4 部署包的六份 manifest 納入 `tests/k4_bundle_manifests/`，乾淨 checkout 也能重跑板測稽核。
- R4：INT06 因實板身分缺見證紀錄，降為 PARTIAL。
- R5：PASS 列不再把失敗嘗試列為證據，改記在 limitations。
- R6：判定邏輯抽成 `decide()`，並以單元測試涵蓋 candidate 路徑。
- R7–R9：修正 CC07、CT03/CT06、LAB01 的文字；`fv doctor` 對無法執行的工具回報 TOOL_MISSING／TIMEOUT。
- REL01 的乾淨 checkout 流程加入負控制、release-check 與六份板測紀錄重新稽核。

## 2026-12-10 2.0 目標契約 staging 與鎖定

- Owner 在硬體 ADR-0029 核准 `fv2-pynq-k4_75`（提交 2c76601，sha256 a77f2a9a…，hardware f7272017）。
- 從 Git 物件放進 `contracts/staging/`，20 項獨立檢查與硬體端 verify 都通過（k7-v2-target-staging-20261210T093541Z-25e5b1cb）。
- 寫入 `contracts/target.lock.json` 的 `v2_targets`，狀態 APPROVED_STAGED（ADR 0022）。依規範 §144，各模組在 2.0 上通過前，`fv` 仍以 UNSUPPORTED_TARGET 拒絕把它當建置目標。
- 相容性比較與遷移計畫：[V2_COMPATIBILITY.md](docs/contracts/V2_COMPATIBILITY.md)。1.0 的 lock 與 profile 位元組不變。
- release-check 的 target blocker 改由 lock 推導，現在只剩實板見證與 H2。
