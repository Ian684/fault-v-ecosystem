# Fault-V Ecosystem 驗收報告

狀態為 `IN_PROGRESS`，發行預檢結果為 `RELEASE_BLOCKED`。2026-12-07 的驗收矩陣有 47 項必驗通過、27 項部分完成、6 項尚未執行。八項選配尚未執行。最新預檢核對 228 份收據，並拒絕缺少實板原始紀錄及把 RTL 標成實板的測試。 [驗收矩陣](docs/acceptance/ACCEPTANCE.csv) · [發行預檢](evidence/k9-release-preflight-20261207T131624Z-cddaf2fa/receipt.json)

Fault-V 1.0 硬體來源固定在 `78ac5dafed39086dcfbdd36641ed08dff7d4b1d8`。原 ASIC UART loader 與 FPGA 固定 ROM 各有獨立契約。這批驗證採主機、FaultSim 和 RTL。2.0 採用版本、相符的實板部署和 H2 證據仍待交接。 [目標鎖檔](contracts/target.lock.json) · [硬體交接](docs/coordination/HANDOFF.md)

| 模組 | 已記錄的驗證 | 仍待驗收 |
| --- | --- | --- |
| FaultSim | 194 組 CPU 案例、Spike 差分、UART/DMEM/DMA/DOT4 行為 | 對應核准的 2.0 契約重新驗證 |
| FaultSDK | SDK 韌體套件、v1 UART 啟動、12 個 custom wrapper、引擎介面與離線封包核對 | 實板 transport 的鎖定、逾時與復原 |
| FaultNN | 可攜整數算子及串流 Conv1D，25,507 個 UBSan 與獨立整數參考案例 | 完整算子選擇、共同負載與 2.0 路徑 |
| FaultCC | 四個凍結完整模型均符合 ONNX 參考，完成 FaultSim 與 v1 RTL，並完成連結後的 IMEM、DMEM 和實測堆疊核對。公開 CLI 產出的 Paderborn GAP 套件也通過兩次新 RTL 開機 | 公開 CLI 語音封包的 RTL 比對與正式 2.0 驗證 |
| FaultOS | 兩種協作排程、三種負載的等候分位數、引擎所有權、分類器交錯執行與 52 項定向復原檢查 | 核准的實板執行與串流狀態復原 |
| FaultDebug | 腳本、重播、五項執行故障定位、VCD 與 RTL profiler | 其餘計數器、跨系統錯誤與相容項目 |
| FaultLab | 版本核對、歷史 PPA、RTL 配對、軟體突變、v1 有界證明、FPGA 設計探索 | 完整 B0–B11 比較、證明審查、H2、實板和研究統計 |
| FaultStudio | 本機展示、RTL 操作動畫、C 韌體及兩個完整 ONNX 模型的 SDK 編譯與匯出、分類頭的 FaultSim 除錯 | 通用工作區及裝置準備與收據回收 |

各結果的執行命令、版本、輸出與雜湊可從驗收矩陣和階段紀錄重跑。 [開發狀態](STATUS.md) · [K5 證據](docs/acceptance/K5_REPORT.md) · [K6 瀏覽器證據](docs/acceptance/K6_REPORT.md)

四個整合情境 A–D 仍在驗收。A 的一般 C 韌體已完成 v1 RTL 啟動與兩次 K4_75 實板啟動，實板回報正確的停機原因及程式狀態。實板 UART、GPIO 及交易資料仍待收集。B 已比對凍結語音及軸承模型的 ONNX、FaultSim 與 v1 RTL 全部 logits。C 已透過 v1 RTL 驗證雙 AI 與非 AI 交錯負載及獨立復原韌體。B 的兩個模型已各完成兩次實板開機，完整驗收仍有待項目。C 已完成正常工作負載的實板驗證，亦已完成獨立的板端資源衝突與重送驗證。D 已比對 B3 實際執行與 FPGA 設計探索，仍需完整共同比較、消融與 H2。 [整合紀錄](docs/acceptance/K8_REPORT.md)

主要語音模型的正式 INT8 結果比 FP32 低 3.51 個百分點。Paderborn 的留出軸承泛化仍不足。 [模型與資料交接](docs/coordination/HANDOFF.md)

Claude 的核心工程與研究判定由硬體專案正式交接。生態系這批 v1 結果只涵蓋上表範圍。競賽資格維持 `UNKNOWN`。本機資料、展示和報告均留在工作區，最終審核與結案核准仍待完成。 [本機展示](packages/fault-studio/dist/showcase.html)

共享 G8 實板紀錄通過獨立重算。12,000 個不同的語音留出視窗來自正式測試清單，1,801.8 秒壓力期間 1,420,000 次輸出均一致，其中 1,408,000 次是重播。這筆結果已列入 INT06。 [板端獨立核對](evidence/k8-g8-board-audit-20261207T035848Z-d94c4f0d/receipt.json)

研究主張索引現有十項可核對的主張，包含四個模型的記憶體、Paderborn 公開編譯封包及 K4 復原。索引驗證拒絕把 G8 封存重算標為新實板執行。 [主張索引](docs/research/CLAIMS.csv) · [核對收據](evidence/k5-evidence-index-20261207T130744Z-d1633eba/receipt.json)

情境 A 新增兩次 K4_75 實板 FIFO 遙測。兩個 DMA 資料字、DOT4 結果、進度、時間戳與 CRC 均符合 XSim。 [實板遙測](evidence/k8-k4-physical-a-20261207T061638Z-3625f0ff/receipt.json)

情境 B 已在 K4_75 上核對完整的凍結語音與軸承模型，各兩次實板開機。此結果證明所測 tune 輸入的整數推論輸出一致。 [語音](evidence/k8-k4-physical-b-20261207T063605Z-1ae4f8dd/receipt.json) · [軸承](evidence/k8-k4-physical-b-20261207T063350Z-0b2fc460/receipt.json)

情境 C 已在兩次 K4_75 實板開機核對單模型、雙模型交錯與非 AI 排程。故障復原也有獨立 RTL 和實板收據。 [實板驗證](evidence/k8-k4-physical-c-20261207T064515Z-7c1e97df/receipt.json)

情境 C 的資源衝突與重送另以獨立韌體在實板驗證兩次，兩次都完成 256 個 DMA 字並回報 DOT4 重送結果 10。 [復原驗證](evidence/k8-k4-physical-c-20261207T064802Z-21ba805b/receipt.json)

- G6 語音 tune 的 RTL 原始週期已重算。每種憑證方案各有 68 筆 class-only 觀測，均無提前退出。各策略的視窗不同，正式配對消融仍待補齊。 [收據](evidence/k8-g6-policy-audit-20261207T090757Z-cf0975cf/receipt.json)
- 情境 D 可在本機 FaultStudio 檢視兩項稽核。版面標註 G6 視窗分配與 G7 延遲估算口徑。 [瀏覽器收據](evidence/k6-studio-demo-20261207T103123Z-eff86fe6/receipt.json)

本機展示與波形操作已重新錄製。瀏覽器驗證套件包含實際編譯、取消及下載驗證。 [本機展示](packages/fault-studio/dist/showcase.html) · [操作動畫](evidence/k6-studio-animation-20261207T125233Z-359e71b1/operation.webp) · [瀏覽器收據](evidence/k6-studio-compiler-20261207T125208Z-ed25b515/receipt.json)
