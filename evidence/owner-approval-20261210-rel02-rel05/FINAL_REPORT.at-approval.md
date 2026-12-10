# Fault-V Ecosystem 驗收報告

狀態：`IN_PROGRESS`，發行預檢為 `RELEASE_BLOCKED`，**尚未經 owner 審核與核准**。本報告是技術草稿，不代表已發布或已結案。

2026-12-10 驗收矩陣：80 項必驗（E）中 **54 項 PASS、22 項 PARTIAL、4 項 NOT_RUN**；8 項選配（O）均未執行。INT06 依獨立審核 R4 由 PASS 降為 PARTIAL（實板身分缺見證紀錄）。2.0 目標契約已由 owner 核准（硬體 ADR-0029），經 staging 驗證後鎖定為 APPROVED_STAGED（ADR 0022），CT08 通過；各模組在 2.0 上通過前，它還不是建置目標。未通過的 26 項都需要下列至少一項，生態系這一端無法自行補上：核准的 2.0 目標契約、相符的實板部署、Claude 的 G10 凍結研究結果、H2 實體設計證據，以及人工審核。 [驗收矩陣](docs/acceptance/ACCEPTANCE.csv) · [開發狀態](STATUS.md)

## 範圍與版本

- 硬體來源：Fault-V 1.0 釘選於 `78ac5dafed39086dcfbdd36641ed08dff7d4b1d8`，ASIC UART loader 與 FPGA 固定 ROM 各有獨立契約。 [目標鎖檔](contracts/target.lock.json)
- 模型與資料：語音 G1 凍結 `120ffe9`、Paderborn G1 凍結 `5d4b261`；測試集結果以 `f068da4`、`a5a1389` 公布，生態系獨立重算一致（LAB02）。
- 證據等級：`HOST`、`SIM`（FaultSim）、`RTL`（XSim／Verilator）、`SYNTH`、`FORMAL_BOUNDED`、`PHYSICAL`（K4_75 實板，v1 路徑）、`HISTORICAL`（封存數字，不當新量測）。
- 遠端操作：本倉庫沒有設定任何 Git remote，沒有 push、tag 或 release；所有資料、展示與報告都留在本機。
- 授權：生態系原始碼採 MIT（與硬體倉庫相同）；資料集、外部核心與工具鏈保留各自條款。 [ADR 0021](docs/adr/0021-owner-authorization-and-license.md)

## 各模組

E 數欄依序為 PASS／PARTIAL／NOT_RUN。

| 模組 | E | 已驗證（證據等級） | 未達與原因 |
| --- | --- | --- | --- |
| Contract | 7/0/1 | v1 兩種目標契約、鎖檔與雜湊、相容規則（HOST） | CT08：2.0 權威快照與遷移矩陣，需核准的 2.0 契約 |
| FaultSim | 8/0/0 | 194 組 CPU 案例、Spike 差分、UART／DMEM／DMA／DOT4（SIM，對 RTL 差分） | — |
| FaultSDK | 6/2/0 | 韌體建置、v1 UART 啟動、custom wrapper、離線封包與 transport 準備（SIM／RTL） | SDK07 實板 transport 的鎖定、逾時與復原；SDK08 2.0 韌體上板 |
| FaultNN | 5/0/1 | 可攜整數算子、串流 Conv1D、UBSan 與獨立整數參考（HOST／RTL） | NN06：2.0 state／certified 模式 |
| FaultCC | 7/0/1 | 四個凍結模型由公開編譯器產出並通過 FaultSim 與兩次 RTL 開機；逐 pass 稽核 62 個已知突變全抓到（HOST／SIM／RTL） | CC08：2.0 各 backend 的真 codegen |
| FaultOS | 5/0/1 | 兩種協作排程、雙 AI 加非 AI 交錯、引擎所有權與復原；公開 `fv os build`（SIM／RTL／PHYSICAL v1） | OS03：採納目標上的串流 epoch 狀態 |
| FaultDebug | 4/1/0 | 腳本、重播、故障定位、VCD、RTL profiler、離線 FIFO profile（SIM／RTL） | DBG05：2.0 實板 trace 與計數器 |
| FaultLab | 6/6/0 | 測試集獨立重算、原版測試與 B0–B2、B3–B5 外部核心、突變、有界證明、FPGA DSE（HOST／RTL／SYNTH／FORMAL_BOUNDED） | LAB04、LAB10、LAB11 等 G10 與 2.0 凍結；LAB06 乘法正確性與採納目標的證明範圍；LAB09 跨倉庫證據遷移；LAB12 H2 |
| FaultStudio | 5/1/0 | 本機服務、工作區許可清單、三個軟體情境與 CLI 一致、安全負測試（瀏覽器 E2E） | UI04：實板 prepare／ingest 的完整 API |
| Integration | 0/7/1 | 情境 A–C 在 v1 RTL 與 K4_75 實板走通；跨模組負控制（RTL／PHYSICAL v1） | INT01–INT08：2.0 真 RTL 與實板、正式採納目標；INT06 需 owner 或裝置見證 |
| Release | 0/4/1 | release 預檢 fail closed；乾淨 checkout 在 Windows 與 Linux 重跑主機測試、情境 A 的 RTL、情境 B 四個套件與情境 C 的 FaultOS 套件；來源封存與 SBOM（HOST／RTL） | REL02 獨立審核；REL04 授權與最終套件；REL05 owner 核准 |

各列的命令、輸出與雜湊見驗收矩陣，以及 [K0](docs/acceptance/K0_REPORT.md)–[K8](docs/acceptance/K8_REPORT.md) 各階段報告。

## 已測與未測能力

已測（有收據，可重跑）：

- 一般 C 程式從 Studio 或 CLI 建置，經 FaultSim、FaultDebug、v1 RTL 到 K4_75 實板（情境 A）。
- 四個凍結 ONNX 模型由公開編譯器自動部署，FaultSim 與兩次 RTL 開機的 logits 全部一致，兩個模型在 K4_75 上各開機兩次（情境 B）。
- FaultOS 雙分類器加非 AI 任務的交錯排程與故障復原，RTL 與 K4_75 實板都已驗證（情境 C）。
- 測試集指標的獨立重算：混淆矩陣、macro-F1、各軸承準確率、bootstrap 信賴區間與公布值完全相同。
- 原版 v1 的 10 個測試檔、123 項全部實際執行，包括在釘選的 LibreLane 映像中執行的 ASIC 天線測試；B0–B2 新 RTL 重現原版的 5.20 倍。
- 在 `7d2f77b` 的乾淨 checkout 重跑以上軟體與 RTL 主結果，產出的位元組與先前驗證過的版本相同。 [發布流程](evidence/k9-release-profile-20261210T073816Z-a31ce015/receipt.json)

未測或不在範圍內：

- 任何 2.0 目標：沒有核准的 2.0 契約，K7 全部未執行。
- 2.0 實板自動部署、實板單步除錯、CPI 與 MAC 使用率。
- B6–B11 正式配對消融（需 Claude 的 G10 registry 凍結與測試執行）、H2 實體設計 signoff。
- 實板層級的 transport 鎖定與自動復原。

## 研究結果與限制

- 語音主模型 INT8 比 FP32 低 3.51 個百分點，超過 2 點的上限；GAP QAT 提高 1.89 點。兩者都如實保留。
- Paderborn 留出軸承的泛化不足：flat INT8 54.52%、GAP INT8 46.47%，信賴區間很寬。
- 主張與證據的對應記錄在 [CLAIMS.csv](docs/research/CLAIMS.csv)，共 10 項，每項都綁定 run ID 與收據雜湊。核對工具拒絕了 8 個錯誤主張，包括把封存資料當成新的實板執行。 [限制](LIMITATIONS.md) · [相容性](COMPATIBILITY.md)

## 跨倉庫與核准狀態

| 項目 | 狀態 |
| --- | --- |
| Claude 核心工程與研究 | 由硬體專案判定；2026-12-10 checkpoint 為 `13e1def`，G10 stage-2 尚未凍結 |
| 2.0 目標契約 | 未核准，K7 阻塞 |
| `ECOSYSTEM_COMPLETE` | 未達成 |
| `ECOSYSTEM_RELEASE_CANDIDATE` | 未達成（需 79 項 E 技術通過） |
| 獨立審核（REL02） | 已由獨立工作階段完成（本機分支 review/rel02-2026-12，fa9191c）：無 critical、1 high、15 medium；R1–R9 已於 2026-12-10 修正或改寫。仍需審核者複驗修正與 owner 核准 |
| Owner 審核與核准（REL05） | 待辦 |
| 競賽資格 | `UNKNOWN`，由主辦單位確認，不由 agent 判定 |

[硬體交接](docs/coordination/HANDOFF.md) · [發行說明](RELEASE_NOTES.md) · [執行手冊](docs/RUNBOOK.md)
