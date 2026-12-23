# Fault-V Ecosystem 驗收報告

狀態：80 項必驗全部通過，發行檢查判定為 `RELEASE_CANDIDATE`。owner 核准本版後，生態系狀態為 `ECOSYSTEM_COMPLETE`（核准紀錄見下方 REL05 列）。owner 於 2026-12-10 核准本報告（REL05）與獨立審核（REL02），核准紀錄見 [owner 核准](evidence/owner-approval-20261210-rel02-rel05/receipt.json)。`main` 在 2026-12-23 經 owner 同意推到公開倉庫 [Ian684/fault-v-ecosystem](https://github.com/Ian684/fault-v-ecosystem)；沒有 tag 或 GitHub release，之後的發布要另外核准。整個 Fault-V 2.0 是否結案，還要看硬體專案自己的判定。內容有實質變更時需再請 owner 核准。2026-12-11 為記錄 OS03 通過而更新本報告，owner 當天再核准（[核准紀錄](evidence/owner-approval-20261211-rel05-os03/receipt.json)）。同日再更新以記錄 INT07 與 SDK07 通過，owner 當天再核准（[核准紀錄](evidence/owner-approval-20261211-rel05-int07-sdk07/receipt.json)）。2026-12-12 再更新：記錄 G10 獨立重算、第二次整體複審的修正，並改正三處過時的描述，owner 當天核准（[核准紀錄](evidence/owner-approval-20261212-rel05-g10/receipt.json)）。同日再更新：選配 O04 改為 REJECTED_OPTIONAL，並記錄 Studio 的 G10 頁面，owner 當天核准（[核准紀錄](evidence/owner-approval-20261212-rel05-o04-studio/receipt.json)）。同日再更新：記錄 G10 主語音格實板量測的獨立重算，owner 於 2026-12-13 核准（[核准紀錄](evidence/owner-approval-20261213-rel05-g10-board/receipt.json)）。2026-12-13 再更新：依文件一致性檢查修正過時的描述（證據等級、未通過原因、已測與未測能力、乾淨 checkout 結果），owner 當天核准（[核准紀錄](evidence/owner-approval-20261213-rel05-stale-fixes/receipt.json)）。

2026-12-23 驗收矩陣：80 項必驗（E）中 **80 項全部 PASS**（2026-12-11 OS03、INT07、SDK07 改為 PASS；2026-12-17 LAB12 改為 PASS；2026-12-18 LAB10 改為 PASS，只限 CERT 模擬；2026-12-19 INT04、REL01 改為 PASS；2026-12-21 LAB11 改為 PASS；2026-12-23 LAB04、INT05、REL03、REL04 改為 PASS）；8 項選配（O）中 6 項 PASS（O01、O02、O05、O06、O07、O08；O07 依 owner 縮減的範圍於 2026-12-21 通過；O02 先在 H2T-1 RTL 模擬，2026-12-19 也在第二個 2.0 目標實板通過）、2 項 REJECTED_OPTIONAL（O03：釘選的 v1 與 2.0 RTL 沒有除錯模組，依規格不開發；O04：硬體 G0 判定 H-P 不成立，硬體 ADR-0007，G10 登錄 R07）。2.0 目標 `fv2-pynq-k4_75` 經 owner 核准（硬體 ADR-0029）、staging 驗證（ADR 0022）、各模組在 2.0 RTL 通過（ADR 0023）、由 agent 依 owner 授權上板 16/16 通過（ADR 0024；至今共三次）後，已啟用為 `ACTIVE`（ADR 0025）。第二個 2.0 目標 `fv2-pynq-h2t-k4_62`（硬體 80e8693，含 H2T-1 中斷與 H2T-4 狀態存回）在 RTL 移植（ADR 0042）與 owner 上板 20/20 通過後也啟用為 `ACTIVE`（ADR 0045）；預設目標仍是 k4_75。2026-12-23 兩個 2.0 目標都換成修好計數錯誤的韌體，模擬、證明與上板全部重跑通過，舊韌體的紀錄保留（ADR 0058）。INT06 依獨立審核 R4 補上 owner 見證與裝置紀錄後通過。第三次上板補上 bitstream 不符、reset 邊界、鎖競爭與期限控制，INT07 與 SDK07 經兩輪獨立審查後通過。agent 的上板金鑰已在當天撤除（登入被拒）；sudo 規則與 runner 由 owner 刪除（owner 確認，agent 無法讀回）。G9 的 E41–E45 都已由生態系從原始資料獨立重算（ADR 0031、0033、0035），H2 的 DSE 歷史也與原始紀錄核對一致（ADR 0036），LAB12 因此通過。LAB10 以獨立整數推論核對 G10 B8/B9 的憑證判定與 CERT 模擬 RTL 的區間掃描後通過（ADR 0037）；上板目標仍沒有憑證路徑。REL03、REL04 在 owner 作實板見證、發行檢查判定為候選後通過。G10 結果已在 2026-12-12 由生態系從原始紀錄獨立重算，數字與判定完全一致；主語音格的實板量測（硬體 76ef32f）也經獨立重算，B10、B7 的實板 L2 與 SIM 逐 hop 相同，B6 只核對正確性（LAB11 在 G10b 補上開銷紀錄後通過；LAB04、INT05 在 2026-12-23 的正式比較後通過）。 [驗收矩陣](docs/acceptance/ACCEPTANCE.csv) · [開發狀態](STATUS.md)

## 範圍與版本

- 硬體來源：Fault-V 1.0 釘選於 `78ac5dafed39086dcfbdd36641ed08dff7d4b1d8`，ASIC UART loader 與 FPGA 固定 ROM 各有獨立契約；2.0 目標 `fv2-pynq-k4_75` 契約 sha256 `1c6eeb44…`，狀態 `ACTIVE`（預設）；第二個 2.0 目標 `fv2-pynq-h2t-k4_62` 契約 sha256 `bb8c0138…`，狀態 `ACTIVE`；兩者的韌體都來自硬體 commit `adf656b`（ADR 0058，2026-12-23 前是 `f7272017` 與 `80e8693`）。 [目標鎖檔](contracts/target.lock.json)
- 模型與資料：語音 G1 凍結 `120ffe9`、Paderborn G1 凍結 `5d4b261`；測試集結果以 `f068da4`、`a5a1389` 公布，生態系獨立重算一致（LAB02）。
- 證據等級：`HOST`、`SIM`（FaultSim）、`RTL`（XSim／Verilator）、`SYNTH`、`FORMAL_BOUNDED`、`PHYSICAL`／`BOARD_MEASURED`（K4_75 實板：v1 路徑與預設 2.0 目標；H2T K4_62 實板：第二個 2.0 目標；K4_50 實板：G10 主語音格與 G10b 心電圖）、`HISTORICAL`（封存數字，不當新量測）。
- 遠端操作：只有一個 Git remote，是公開倉庫 Ian684/fault-v-ecosystem。每次 push 都先經 owner 同意；沒有 tag 或 GitHub release。資料集不在倉庫裡。
- 授權：生態系原始碼採 MIT（與硬體倉庫相同）；資料集、外部核心與工具鏈保留各自條款。 [ADR 0021](docs/adr/0021-owner-authorization-and-license.md)

## 各模組

E 數欄依序為 PASS／PARTIAL／NOT_RUN。

| 模組 | E | 已驗證（證據等級） | 未達與原因 |
| --- | --- | --- | --- |
| Contract | 8/0/0 | v1 兩種目標契約、2.0 權威快照與遷移矩陣、鎖檔與雜湊、啟用依據每次重新核對（HOST） | — |
| FaultSim | 8/0/0 | 194 組 CPU 案例、Spike 差分、UART／DMEM／DMA／DOT4（SIM，對 RTL 差分） | — |
| FaultSDK | 8/0/0 | 韌體建置、v1 UART 啟動、custom wrapper、離線封包；2.0 使用者 C（Zmmul）經 FaultSim、RTL 到實板（SIM／RTL／BOARD_MEASURED）；2.0 實板鎖競爭、期限、復原與主機金鑰釘選（BOARD_MEASURED） | — |
| FaultNN | 6/0/0 | 可攜整數算子、串流 Conv1D、UBSan、獨立整數參考；2.0 state、FAST_GAP、epoch、B6 全量重算在 RTL 與實板每個 hop 一致（HOST／RTL／BOARD_MEASURED） | —（認證輸出在此目標停用，依規拒絕） |
| FaultCC | 8/0/0 | 四個凍結模型由公開編譯器產出並通過 FaultSim 與兩次 RTL 開機；逐 pass 稽核 62 個已知突變全抓到；2.0 降階到綁定的 fv2c／fw2（HOST／SIM／RTL／BOARD_MEASURED） | —（B7、B8/B9、joint/adaptive 在此目標拒絕） |
| FaultOS | 6/0/0 | 兩種協作排程、雙 AI 加非 AI 交錯、引擎所有權與復原；公開 `fv os build`；2.0 上不改程式碼通過 RTL 與實板；2.0 定序器 job HAL（所有權、ticket、sticky error、epoch、drain、取消、完成唯一）在 2.0 RTL 通過，九個 mutant 都被抓到，獨立審查兩輪（SIM／RTL／PHYSICAL） | 無未通過列。限制：2.0 定序器 HAL 在 RTL 與兩個 2.0 目標的實板（os_seq 案例）都通過；這個目標上 CPU 存取 DMEM 會等定序器做完，任務發出的取消無法中止執行中的工作，只能標記並 drain；DMA 所有權與即時逾時只在 v1 K4 驗證；2.0 串流中途重置只用綁定的 NN 韌體驗證 |
| FaultDebug | 5/0/0 | 腳本、重播、故障定位、VCD、RTL profiler、離線 FIFO profile（SIM／RTL） | —（2.0 實板離線 profile 與 Studio API；physical single-step 停用，CPI／MAC 未擷取） |
| FaultLab | 12/0/0 | 測試集獨立重算、原版測試、30 位病患上 B0–B5 對 2.0 的正式比較（SIM，另有實板）、突變、有界證明、FPGA DSE；H2 實體設計的身分、面積、時序、LVS、能耗與 DSE 歷史由原始資料重算（HOST／RTL／SYNTH／FORMAL_BOUNDED／ROUTED） | 無未通過列。限制：LAB04 比的是時脈週期，不是時間或耗電；LAB06 的 2.0 形式證明只涵蓋 ring checker 與 dot engine，定序器 FSM 只有模擬 |
| FaultStudio | 6/0/0 | 本機服務、工作區許可清單、三個軟體情境與 CLI 一致、安全負測試；2.0 面板顯示 RTL 與實板結果、2.0 建置工作（瀏覽器 E2E） | —（2.0 prepare／ingest 以封存實板紀錄離線驗證；板子存取已關閉，沒有 Studio 直連實板） |
| Integration | 8/0/0 | 八模組在兩代目標的相容與回歸（INT01）；情境 A–C 在 v1 RTL 與 K4_75 實板走通；跨模組負控制（RTL／PHYSICAL）；2.0 實板 bitstream 不符與 reset 邊界控制（BOARD_MEASURED）；INT04：第二個 2.0 目標實板上兩個 AI 模型共用定序器（FaultOS 狀態存回）加一個非 AI 工作，交錯與單獨輸出逐位元相同，模型 B 只用自己的 ring 遮罩復原（BOARD_MEASURED） | 無未通過列。INT05 的 PPA 是佈線結果（H2、H2C），沒有晶片，也沒有實測能量 |
| Release | 5/0/0 | 發行檢查 fail closed，27 個竄改與假 PASS 測試都被拒絕；乾淨 checkout 在 Windows 與 Linux 各跑 647 項單元測試和整套 profile，含從 checkout 新跑的 K4_75 實板 17/17 與離線重審（BOARD_MEASURED）；原始碼發行包、SBOM 與 manifest，重建雜湊相同；owner 為 15 次實板執行作見證（HOST／RTL／BOARD_MEASURED） | 無未通過列。限制：設備紀錄只能識別見證當天的板子，過去的執行靠 owner 的陳述；H2 身分依 owner 2026-12-17 決定綁定 2.0 H2 so2 簽核（ADR 0032） |

各列的命令、輸出與雜湊見驗收矩陣，以及 [K0](docs/acceptance/K0_REPORT.md)–[K8](docs/acceptance/K8_REPORT.md) 各階段報告。

## 已測與未測能力

已測（有收據，可重跑）：

- 一般 C 程式從 Studio 或 CLI 建置，經 FaultSim、FaultDebug、v1 RTL 到 K4_75 實板（情境 A）。
- 四個凍結 ONNX 模型由公開編譯器自動部署，FaultSim 與兩次 RTL 開機的 logits 全部一致，兩個模型在 K4_75 上各開機兩次（情境 B）。
- FaultOS 雙分類器加非 AI 任務的交錯排程與故障復原，RTL 與 K4_75 實板都已驗證（情境 C）。
- FaultOS 在 2.0 定序器上的 job HAL：模型每個 hop 當成 HAL 工作執行，兩次 RTL 開機逐字等於獨立參考，所有權、錯誤、epoch、drain、取消檢查都通過。 [收據](evidence/k7-v2-os-seq-20261223T095941Z-19c6d84e/receipt.json)
- 測試集指標的獨立重算：混淆矩陣、macro-F1、各軸承準確率、bootstrap 信賴區間與公布值完全相同。
- 原版 v1 的 10 個測試檔、123 項全部實際執行，包括在釘選的 LibreLane 映像中執行的 ASIC 天線測試；B0–B2 新 RTL 重現原版的 5.20 倍。
- 在 `c87da79` 的乾淨 checkout 重跑以上軟體與 RTL 主結果（Windows、Linux 各 150 個測試），產出的位元組與先前驗證過的版本相同；G8 K4_75 與 G10 K4_50 兩份 2.0 實板紀錄稽核也在乾淨 checkout 重跑，結果與封存收據相同。 [發布流程](evidence/k9-release-profile-20261212T172100Z-4b0ac580/receipt.json)
- G10 主語音格：B6–B10 正式配對消融（SIM）與 K4_50 實板量測（B10、B7、B6，owner 操作）都由生態系從原始紀錄獨立重算。實板三組各 13,312 個 hop 全部正確，B10、B7 的實板 L2 與 SIM 逐 hop 相同，B7/B10 中位數 1.0961（`k8-g10-board-audit-20261212T145559Z-e9875c7f`）。FaultStudio 情境 D 顯示兩者並經瀏覽器核對（`k6-studio-g10-20261212T171923Z-41396cbc`）。
- O07／G10b 第三個資料集（2026-12-21，硬體 ADR-0037 登記，PTB-XL 1.0.3 心電圖）：生態系從 720 個原始逐格紀錄重算 48 組比值與信賴區間，與硬體一致（G10b-R 成立，B6/B10 18.69；G10b-J 不成立，B7/B10 0.84，為事先登記的負面結果）；fold 10 準確率以生態系自己的 INT8 參考從原始資料重算一致（flat s1 67.67%）。K4_50 實板（agent 經 owner 同意上板）：fold 10 全部 2,198 筆、274,750 個完整窗口，類別與 logit 0 個不一致；B10、B7 實板 L2 與 SIM 逐 hop 相同，B7/B10 0.8407。LAB11 缺的開銷紀錄（每個 job 的 L1、各區域讀寫量、stack 高水位）也由生態系從原始紀錄核對：心電圖 720 格與語音補充 15 格全部齊全，報告的 63 個數字重算一致。 [開銷稽核](evidence/k8-lab11-overhead-audit-20261221T141803Z-cf7cb45b/receipt.json)第一次上板因上板工具送料過快使輸出 FIFO 溢位，失敗紀錄保留，修正後重跑。範圍依 owner 決定縮減：第四個資料集、額外外部 core、100 MHz 與實測能量都不做。 [上板](evidence/k8-g10b-board-20261221/receipt.json) · [實板稽核](evidence/k8-g10b-board-audit-20261221T130748Z-0c4e47f1/receipt.json)
- 選配（2026-12-13，Codex 實作、Claude 驗證重跑）：FaultSim `--cycles accurate` 預測 v1 每條指令的完成週期，5 個凍結套件與另外 16 個未參與規則推導的封存套件在 XSim 上逐筆 0 誤差；FaultCC 支援一維 depthwise 卷積（FaultSim 與兩次 v1 RTL 與 NumPy 一致，四個主模型套件不變）；選用的串流 head 讓四個主網路的 activation 峰值降 49–71%，輸出與凍結 oracle 完全相同（只在主機 C 量測）；O08 以既有的 v1 使用者韌體實板紀錄通過。
- G9 H2 簽核（硬體 f319ccc，sky130A，25 MHz）由生態系從原始報告獨立重算：時序 6,000 條路徑 0 違規（最差 setup +8.40 ns、hold +0.137 ns）、LVS 0 錯（負控制 43 錯被抓到）、密度 8,729 個視窗全過、11 個大檔雜湊相符，5 個負控制全被拒絕。屬 ROUTED，不是矽晶；密度上限取自硬體證據檔。 [稽核](evidence/k8-g9-signoff-audit-20261217T000753Z-06c23dda/receipt.json)
- G9 其餘四項（硬體 ce62832 判定 PASS WITH DOCUMENTED SHORTFALLS）也由生態系重算：E41 H1／H2 使用同一工具、PDK、標準元件庫與 18 顆 SRAM；E43 平均電遷移最大為上限的 20.0%（上限取自 PDK 規則檔）；E44 八個布局試驗的繞線溢出取自原始紀錄，H1、H2 都選溢出為 0 的最小晶粒；E45 以閘級模擬活動率算出 25 MHz 工作時 42.18 mW、每次推論 35.32 µJ，SRAM 功耗由 liberty 重算一致，閘級輸出 24/24 與 RTL 相同。H2 DSE 歷史表 24 項主張與原始紀錄一致。 [E41/E43](evidence/k8-g9-gate-audit-20261217T020054Z-7cf09b6c/receipt.json) · [E44/E45](evidence/k8-g9-e44-e45-audit-20261217T073817Z-04526e88/receipt.json) · [DSE 歷史](evidence/k8-h2-dse-history-20261217T075717Z-983208fb/receipt.json)
- 2026-12-18（Codex 實作、Claude 重跑後併入）：LAB10 用自寫的整數推論重算 G10 封存的 B8/B9 紀錄，53,136 個 hop 的憑證判定全部一致；SEQ_CERT=1 的 RTL 在 Verilator 新跑 14 個登記格，1,564 次區間掃描一致；10 種攻擊控制（過期 epoch、錯 round、偽造邊界與判定、平手、溢位）都被拒。O02 在 H2T-1 RTL（硬體 90032da）模擬上以 CLINT 計時中斷輪轉三個不讓出的工作，結果等於主機參考，兩個負控制被抓到。H2T-1 的 trace v1 與 Spike 逐筆比對 12 個程式、170 筆一致，misa 與重置後 MTIP 兩處列為給硬體端的發現。 [LAB10](evidence/k8-lab10-cert-20261218T041529Z-e17cc835/receipt.json) · [O02](evidence/o02-h2t1-20261218T035806Z-74d76b38/receipt.json) · [trace v1](evidence/h2t-trace-20261218T041335Z-1ca5b3f1/receipt.json)
- 2026-12-19（Claude 實作與上板，owner 核准 runner 變更與上板方式）：第二個 2.0 目標 `fv2-pynq-h2t-k4_62` 上板 20/20 通過（SDK、12 種 NN、3 種 OS 排程、定序器 OS、INT04 交錯與單獨、O02），各兩次開機，之後啟用為 ACTIVE（ADR 0045）。INT04：兩個模型交錯與單獨跑的每筆輸出都和獨立參考逐位元相同，模型 B 出錯只重啟自己的 ring；限制是非 AI 工作只在定序器工作之間執行。REL01：乾淨 checkout 重跑整套 profile 並新跑 K4_75 實板 17/17。這次上板改走 owner 開的 root Jupyter 終端（ADR 0044），沒有裝 SSH 金鑰與 sudo 規則；上板當時 runner 改版與這個傳輸方式沒有獨立審查；2026-12-20 Codex 做了正確性審查（0 高、2 中），兩個中等問題已修正並在同日第二次上板驗證（新目標再 20/20），當時還沒有安全審查（Codex 拒絕）；2026-12-22 由 Claude 用自寫測試完成，修正 7 個問題，不是人工審查。 [新目標上板](evidence/k8-v2-h2t-board-20261219T153535Z-f86e7e3a/receipt.json) · [REL01 profile](evidence/k9-release-profile-20261219T170306Z-941d1fb0/receipt.json) · [K4_75 上板](evidence/k7-v2-board-20261219T171112Z-e973f061/receipt.json)

- 2026-12-23（owner 先核准登記才打開測試資料）：LAB04 用同一個心電圖模型、同樣 30 位病患，比較 2.0（B10）和三個標準 RISC-V 核心每個 hop 的時脈週期。360 次 RTL 模擬、31,500 個 hop 全部正確；12 組比較中 B10 有 11 組比較少，`ecg5_gap` hop 32 和 CV32E40P（B5）一樣快，不主張。主要比較 B5/B10 是 6.364，95% 信賴區間 [6.363, 6.364]。硬體端用自己的參考模型與統計重算，12 組都一致。另外做、不算驗收，也不在實板見證的清單裡：1.0 晶片的 B0–B2 也跑同樣的格子；六種基準共 720 次執行在 PYNQ-Z2 上重跑，每個數值和它的時脈週期都和模擬相同，硬體端的稽核也一致。 [報告](docs/acceptance/LAB04_REPORT.md) · [模擬](evidence/lab04-registered-20261223T052023Z-6eee3e7a/receipt.json) · [獨立稽核](evidence/lab04-independent-audit-20261223T083209Z-dce02707/receipt.json) · [實板](evidence/lab04-board-20261223T084854Z-57f608fc/receipt.json)
- 2026-12-23：H2C 晶片定案版由生態系直接讀網表和版圖核對，自己做的 LVS 與簽核網表相同；25 MHz 典型角落 setup +10.483 ns、hold +0.197 ns。因為用了 OpenRAM 的 SRAM，不能直接送件。 [稽核](evidence/k8-h2c-wrapper-audit-20261223T040605Z-0a62f37b/receipt.json)
- 2026-12-23：硬體端把 2.0 韌體的取樣計數錯誤評為 High（超過 2^32 個取樣後部分網路會分類錯誤，沒有錯誤訊息），修好後重新發出兩份目標檔（硬體 ADR-0038）。生態系把兩個目標都換過去，2.0 的證據全部重跑：RTL 模擬、每個目標 9 個硬體突變、12 份映像的證明，以及跨過 2^32 的長串流測試（舊韌體在同一個測試會失敗）。上板 k4_75 17/17、h2t 20/20，每案兩次開機，控制測試也通過。跨過 2^32 在生態系只用執行真韌體的模擬驗證；硬體端另有一次實板執行跨過（它的紀錄 EV-FW2-BOARD）。 [決定](docs/adr/0058-repin-fixed-firmware.md) · [k4_75 上板](evidence/k7-v2-board-20261223T105430Z-f9d0459b/receipt.json) · [h2t 上板](evidence/k8-v2-h2t-board-20261223T105707Z-8e1f482d/receipt.json) · [長串流](evidence/fuzz-v2-bound-20261223T095659Z-68e6ca87/receipt.json)
- 2026-12-23：在新韌體的 commit 上，乾淨 checkout 重跑整套 profile，並再跑一次 K4_75 實板 17/17。 [REL01 profile](evidence/k9-release-profile-20261223T111700Z-9ba7eb7e/receipt.json) · [K4_75 上板](evidence/k7-v2-board-20261223T112052Z-aa7aa210/receipt.json)

- 2026-12-23：owner 看過清單後，為 15 次實板執行作見證（五題回答、一句陳述、設備紀錄截圖）。換韌體後有新的執行，所以重新作過一次；紀錄在驗收矩陣 REL03 列。
- 2026-12-22 至 23 新增的工具（不影響驗收列）：`fv v2 prove` 對單一映像證明所有輸入的輸出都等於模型，12 份在 RTL 跑過的映像全部證明成立；1.0 的 DOT4 引擎後端讓 0.512 秒的語音視窗在 25 MHz 下以 0.325 秒算完，含輸入（RTL 模擬，還沒上板）。 [證明](evidence/prove-v2-20261223T100411Z-535533c4/receipt.json) · [引擎後端](evidence/v1-timed-rtl-20261222T222454Z-73c72555/receipt.json)

未測或不在範圍內：

- 2.0 上板目標的認證輸出（SEQ_CERT=0；憑證只在 CERT 模擬驗證，提早中止沒測到）、B7、joint/adaptive 策略與 v1 DMA/DOT4 job HAL：此目標不提供，依規拒絕。
- 單步除錯：上板目標沒有除錯模組（O03 依原始碼稽核拒絕）。搶佔式排程只在第二個 2.0 目標（有 CLINT 中斷）上板通過；預設目標 k4_75 沒有中斷，FaultOS 在其上仍是協作式。
- CPI 與 MAC 使用率（2.0 只有封存實板 OUT_TS 的離線分析）。
- 外部 core 的時間與耗電：LAB04 只比時脈週期。G10 缺的開銷紀錄已在 G10b 補做並由生態系獨立核對，LAB11 因此通過，但語音格的開銷只量了 5 位說話者（owner 決定縮減）。
- 實測能量（owner 決定不買量測儀器，能量數字只有 ASIC 工具估計）、第四個資料集與 100 MHz。
- H2 的多 corner 簽核（只在 TT 簽核，SS 在 25 MHz 不過）、50 MHz 時序與實體晶片量測；SRAM 功耗只有每個時脈一個值，不隨讀寫變化。
- 實板層級的自動復原（2.0 實板已測鎖競爭拒絕與逾時停止後的下一次正常執行；沒有自動重試）。

## 研究結果與限制

- 語音主模型 INT8 比 FP32 低 3.51 個百分點，超過 2 點的上限；GAP QAT 提高 1.89 點。兩者都如實保留。
- Paderborn 留出軸承的泛化不足：flat INT8 54.52%、GAP INT8 46.47%，信賴區間很寬。
- 主張與證據的對應記錄在 [CLAIMS.csv](docs/research/CLAIMS.csv)，共 20 項（含 2.0 的 RTL 與實板主張），每項都綁定 run ID 與收據雜湊，2.0 主張另核對目標契約與硬體 commit。核對工具拒絕了 10 個錯誤主張，包括把封存資料當成新的實板執行。 [限制](LIMITATIONS.md) · [相容性](COMPATIBILITY.md)

## 跨倉庫與核准狀態

| 項目 | 狀態 |
| --- | --- |
| Claude 核心工程與研究 | 由硬體專案判定；2026-12-10 checkpoint 為 `44b991a`，G10 已完成（硬體 20e361e，PASS WITH DOCUMENTED SHORTFALLS，正式判定採 SIM 證據），生態系獨立重算一致（`k5-g10-audit-20261212T062506Z-794d17ec`）；之後 K4_50 主語音格實板重算同樣得到 R03 不支持（`k8-g10-board-audit-20261212T145559Z-e9875c7f`） |
| 2.0 目標契約 | `fv2-pynq-k4_75`：owner 核准（ADR-0029），`ACTIVE`（ADR 0025，新韌體 ADR 0058），預設；`fv2-pynq-h2t-k4_62`：owner 核准（硬體 ADR-0035），`ACTIVE`（ADR 0045，新韌體 ADR 0058） |
| `ECOSYSTEM_COMPLETE` | owner 核准本版後達成 |
| `ECOSYSTEM_RELEASE_CANDIDATE` | 2026-12-23 達成：80/80，沒有阻擋（紀錄在驗收矩陣 REL04 列） |
| 獨立審核（REL02） | 獨立工作階段完成審核（本機分支 review/rel02-2026-12，fa9191c），R1–R9 修正並經審核者複驗；owner 2026-12-10 核准。之後新增的 2.0 實板與啟用結果經增量複審（f6a7c80）並由 owner 核准；2026-12-12 第二次整體複審（cec1354..175b0dd）的 2 個 medium 已修正。之後的變更只有個別審查，由 Codex 和硬體端的 Claude 工作階段做，都是 AI；換成新韌體的變更由實作者自己驗證，沒有另外的獨立審查；沒有第三次整體複審，也沒有專案外的人審查過 |
| Owner 審核與核准（REL05） | 2026-12-10 核准；2026-12-11 更新（OS03）後再核准；2026-12-11 再更新（INT07、SDK07）後再核准；2026-12-12 再更新（G10 重算、第二次整體複審）後再核准；同日再更新（O04、Studio G10 頁面）後再核准；2026-12-13 再更新（G10 實板獨立重算）後再核准；同日再更新（過時描述修正）後再核准；同日再更新（選配項目）後再核准；2026-12-17 再更新（G9 H2 簽核與 H2 身分）後再核准；同日再更新（G9 E41–E45 重算、H2 DSE 歷史、LAB12 通過）後再核准；2026-12-18 再更新（LAB10、O02 通過，LAB04 登記限制，trace v1）後再核准（[核准紀錄](evidence/owner-approval-20261218-rel05-lab10-o02/receipt.json)）；2026-12-19 再更新（INT04、REL01 通過，第二個 2.0 目標 ACTIVE）後於 2026-12-20 再核准（[核准紀錄](evidence/owner-approval-20261220-rel05-int04-rel01/receipt.json)）；2026-12-20 再更新（Codex 一致性檢查的 4 處修正）後再核准（[核准紀錄](evidence/owner-approval-20261220-rel05-consistency/receipt.json)）；2026-12-21 再更新（O07、LAB11 通過）後再核准（[核准紀錄](evidence/owner-approval-20261221-rel05-o07-lab11/receipt.json)）；2026-12-23 再更新（LAB04、INT05、REL03、REL04 通過，80/80；兩個 2.0 目標換成新韌體）後再核准（[核准紀錄](evidence/owner-approval-20261223-rel05-closing/receipt.json)；同日改正兩句過時的「沒有 push」後再核准，[核准紀錄](evidence/owner-approval-20261223-rel05-pushed/receipt.json)） |
| 競賽資格 | `UNKNOWN`，由主辦單位確認，不由 agent 判定 |

[硬體交接](docs/coordination/HANDOFF.md) · [發行說明](RELEASE_NOTES.md) · [執行手冊](docs/RUNBOOK.md)
