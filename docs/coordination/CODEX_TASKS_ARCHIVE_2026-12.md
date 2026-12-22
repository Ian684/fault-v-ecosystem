# 任務交接封存（2026-12-22 之前）

下面是 CODEX_TASKS.md 在 2026-12-22 精簡前的全文，沒有改動。目前狀態看 [CODEX_TASKS.md](CODEX_TASKS.md)。

---

# 交接給 Codex 的剩餘任務

最後更新：2026-12-20，分支基準 main（本次提交）（本機，沒有 remote）。這份文件由 Claude 維護，每完成一項就更新。

## 現況

- 驗收矩陣：80 項必驗 75 PASS、5 PARTIAL（LAB04、LAB11、INT05、REL03、REL04）；8 項選配 5 PASS（O01、O02、O05、O06、O08）、2 REJECTED_OPTIONAL（O03、O04）、1 NOT_RUN（O07）。
- 發行預檢 `RELEASE_BLOCKED`，沒有收據錯誤；阻擋是上面 5 項 PARTIAL 加外部輸入 `board`（實板見證）；`h2` 已依 ADR 0032 放行。
- 2.0 目標兩個都是 ACTIVE：預設 `fv2-pynq-k4_75` @ `f7272017`，選用 `fv2-pynq-h2t-k4_62` @ `80e8693`（ADR 0045）。
- 實板：最近一次是 2026-12-20（ADR 0044 中繼，owner 的 root Jupyter 終端），做完已清除、中繼停止、金鑰刪除。
- 硬體端到 `cf3e40c` 為止的新提交都沒動到釘選路徑（Codex 唯讀檢查 2026-12-20，evidence/k5-codex-consistency-20261220）。

## 規則（不可違反）

- 不 push、不做任何遠端 git。commit 用明確的 `git add <paths>`，trailer `Co-Authored-By: Codex gpt-6.3-astra`。
- 硬體 repo `E:/Codex/Fault_V2_Diamond/fault-v` 只讀，用 `git -C ... show <commit>:<path>`；資料夾 `E:/Codex/Fault_V2_Diamond/data` 可直接讀。
- evidence 只增不刪，失敗紀錄要保留。被測實作不可當自己的 oracle。
- 已 PASS 的列不改狀態。改 `FINAL_REPORT.md` 前要 owner 核准，核准存成 `evidence/owner-approval-<date>-rel05-<tag>/`（before/approved/after-rel05 + receipt.json），再更新 REL05。
- 驗證過的變更要同步 STATUS.md（繁中）、ACCEPTANCE.csv、ADR、`docs/coordination/HANDOFF.md`。AI 審查記為 AI tool，不是 human reviewer。
- 上板、sudo、資格判定、不可逆操作先問 owner。不可替 owner 輸入密碼。
- 目前釘選：2.0 預設 k4_75 @ `f7272017`、選用 h2t-k4_62 @ `80e8693`（兩者 ACTIVE）、v1 `78ac5daf`。

## 常用指令

```
PY=.tooling/fault-cc-env/Scripts/python.exe
$PY -B -m unittest discover -s tests -p "test_*.py"
$PY -B fv.py lab release-check --target fv1-asic-core --spec "C:/Users/anton/.codex/codex-remote-attachments/01a23afa-ff95-7a93-805d-af736ba3cc3a/D8CCF077-C251-400C-80DC-34CD29200429/2-Fault-V_Ecosystem_Codex_Development_Spec.md"
../Fault_V2_Diamond/venv/Scripts/python.exe -B tests/audit_g10_board.py ...   # 需 scipy 的稽核用硬體 venv
```

乾淨 checkout 發行流程：`git worktree add --detach .tooling/release-<commit>`，再跑
`.tooling/fault-debug-env/Scripts/python.exe -B tests/run_release_profile.py --checkout .tooling/release-<commit> --hardware ../Fault_V2_Diamond/fault-v --vivado D:/Xilinx/Vivado/2022.2/bin --spec <spec>`。

## 剩下的任務

### A. 等硬體端（ecosystem 不能自己完成，收到硬體提交後再做）

| 列 | 缺什麼 | 收到後要做的事 |
|---|---|---|
| INT05 | G9 E41–E45 都已獨立稽核（ADR 0031、0033、0035），G9 不再是阻擋原因；仍為 PARTIAL | 完整 DSE／PPA、外部 core 正式比較、主語音格以外的配對實板 |
| LAB04 | 凍結的 G10 登記只有 Paderborn 6 個、fault9 9 個單位，語音對 B3–B5 因容量被拒，所以在這份登記下到不了 30 個配對單位（ADR 0038，2026-12-18）；另缺配對實板，外部 core 只有 out-of-context synthesis | 需要 owner／硬體端做新的前瞻登記，再加上配對實板；B10 相容的時間邊界已在模擬實作（tests/run_lab04.py） |
| LAB11、INT05 | 登錄的開銷紀錄（L1、各區域流量、stack 高水位）、主語音格以外的實板 | 同上 |
| O07 | 第三／四 dataset、100 MHz、可信 energy 等研究延伸 | 屬硬體端研究 |

硬體端時程（2026-12-20 硬體 session 回覆，都是估計）：
- INT05 PPA：H2C（ROUTED）多 corner signoff、P6、P8 算進 INT05（owner 2026-12-20 決定「算進去」；收到後要從原始報告獨立重算，不能直接用硬體摘要）。P5-3 約 12/24–12/27，P6 晚 0.5–1 天，P8 當天。SS 修正併進 P5-3，不保證在 25 MHz 通過；50 MHz 不做；各時脈 SRAM 功耗沒有排，會留在限制裡。
- LAB04／LAB11／O07 合成一份新前瞻登記，由硬體起草（12/21–12/23），owner 核准後凍結。內容：新 dataset（測試單位 ≥30）、新外部 core、開銷計數器（補充 SIM，約 1 天），test split 凍結前密封。舊 G10 e2cd0de 不動。
- 新 dataset 加模型約 1 週（下載要 owner 核准，v2/models/ 是釘選路徑）；新登記 SIM 2–3 天，排在 P5-3 之後（約 12/27 以後）。
- B3–B5、B8/B9 的 FPGA build 和 100 MHz（K4 要加 pipeline，新 bitstream 和新 target）由硬體做，排在 P5-4 之後。上板由 ecosystem 做（每次要 owner 同意）。
- 可信 energy：板上要外接電流量測儀器，要 owner 決定；ASIC 只有工具估計。
- 整體完整結果約 2027 年 1 月上中旬。

硬體端交接檔：`v2/asic/h2/G9_ROUTING_HANDOVER.md`（硬體 repo）。處理任何硬體提交前，先核對 `contracts/target.lock.json` 的全部目標、兩份 2.0 描述檔和 `contracts/h2_identity.lock.json` 的釘選路徑是否被動到。

### A2. 規格判斷（已完成）

- owner 於 2026-12-17 決定核心 H2 身分就是 2.0 H2 so2（ADR 0032），預檢已放行 `h2`。若硬體端重新簽核出新的 GDS／網表，要重做稽核、更新 `contracts/h2_identity.lock.json` 並再問 owner。

### A3. H2T 第二目標（已啟用，ADR 0045；以下依時間由新到舊，較舊的「下一步」都已完成）

- 2026-12-19 上板完成（Claude，owner 開 root Jupyter 終端，ADR 0044）：新目標 20/20 PASS（k8-v2-h2t-board-20261219T153535Z-f86e7e3a），已設 ACTIVE（ADR 0045）；INT04 改 PASS；REL01 改 PASS（k9-release-profile-20261219T170306Z-941d1fb0）。驗收 75 PASS／5 PARTIAL。FINAL_REPORT 已於 2026-12-20 由 owner 核准。Codex 唯讀審查已做（2026-12-20，evidence/k5-codex-review-20261220-runner-relay）：0 高、2 中、1 低、1 nit，沒有安全簽核。**已完成（Codex d7129fb，2026-12-20；Claude 重跑驗證：relay、清理、授權等 32 個單元測試含 localhost HTTP 測試、h2t 20 案例與 REL01 17 案例離線演練全過，runner 雜湊仍是 548b17b7，受保護路徑未動）**：(1) `tests/board_relay.py` 板上代理回傳結果失敗時要有限次重試，不要直接結束；(2) `tests/run_v2_board.py` 清理失敗時保留原本的錯誤，清理狀態另記在收據；(3) 中繼模式的 authorization 欄位改寫成 ADR 0044 的流程（舊收據不改）；(4) ADR 0043 把已過時的候選 runner 段落標為歷史。runner 本身沒改。relay 修正已在 2026-12-20 真板上驗證（evidence/k8-relay-retry-board-20261220）。仍缺安全審查：Codex 2026-12-20 再拒絕兩次（evidence/k5-codex-security-attempt-20261220），需要人或其他審查者。
- 2026-12-19 ADR 0043 已完成（Claude）：INT04 雙模型＋非 AI 在新目標 RTL 通過（k8-v2-int04-20261219T150141Z-9d5966e7，突變 7/7）；O02 走新目標 PL wrapper 通過（o02-board-path-20261219T145639Z-396e8c52）；`run_v2_board.py --target fv2-pynq-h2t-k4_62` 20 個案例離線演練全過（`tests/dry_h2t_board.py`）；上板套件 `tests/make_board_session.py`。板上 runner 改成認得兩個目標，owner 2026-12-19 直接核准（evidence/owner-approval-20261219-runner-h2t，沒有獨立程式審查），已換上 `v2_board_run.py`（548b17b7…）。可選：Codex 12/24 後補一次獨立審查。剩下只差 owner 上板一次（`tests/make_board_session.py` → `session.ps1`）。
- 2026-12-19 已完成：新目標 staging（ADR 0041）與各模組 RTL 移植（ADR 0042，SDK／OS／NN／序列器 OS／除錯 exit 0，突變 9/9），k4_75 回歸 exit 0。下一步：(1) 新目標上板（要 owner）後才能 ACTIVE；(2) 這個版本已有 H2T-4 context 暫存器，INT04 可在此目標先做 RTL；(3) O02 搶占核心改走新目標 PL wrapper，之後可上板。
- 2026-12-19 硬體端核准第二個選用目標 `fv2-pynq-h2t-k4_62`（描述檔在硬體 0404403，sha256 52f4c761…，已上板 62.5 MHz 通過）。預設目標仍是 fv2-pynq-k4_75 @ f7272017。ecosystem 尚未採用，要不要採用等 owner 決定；採用時照下面兩點做，並比照 ADR 0022–0025 的 staging → 各模組 RTL → 實板 → ACTIVE 流程。
- 硬體端 H2T spec v0.3.3 §2（硬體 193bdbb，owner 2026-12-17 決定）：停機模式與 H2 逐位元相同，但列出 7 種例外，t4 修正在兩種模式都生效。例外：忙碌時寫設定（#5）、非 CERT 版本的 0x408/0x40C（#10）、引擎存取 word ≥ 5120 或 RANGE 描述子（#7，bus_err 加 ENGINE 4／RANGE 2）、CERT FC2 退回時取消（#4）、CERT 失敗或 EPOCH 後的 DENSE_BUF（#6）、重置後沒寫過的層表欄位（#8）、新的 +0x8C0／+0x410。
- （已完成 2026-12-20：Codex a971538 做 §2 第 1–8 項盤點與 HAL／模型修正，ADR 0046 提案；Claude 合併後重跑單元測試 123 項，RTL os_seq 兩目標 9/9、INT04 7/7 突變抓到。同日實板 h2t 20/20、k4_75 17/17 用新版 HAL 通過。）原記：等硬體端送出 H2T 目標描述檔時：在 contracts 加入這些欄位；Spike／模擬器模型要對這 7 種例外建模或遮蔽，不能只處理 #5、#10；HAL 初始化檢查要確認仍擋住 #7、#8。在那之前 ecosystem 維持 fv2-pynq-k4_75 @ f7272017。
- 2026-12-18 已完成（Codex 實作、Claude 重跑後併入 main）：LAB10 在 CERT 模擬範圍 PASS（ADR 0037）；O02 在 H2T-1 RTL 模擬 PASS（ADR 0039）；trace v1 與 Spike 逐筆比對 12 個程式 170 筆一致，misa 與重置 MTIP 兩處列為發現（ADR 0040）；LAB04 維持 PARTIAL（ADR 0038）。FINAL_REPORT 已更新為 73／7，owner 當天核准（owner-approval-20261218-rel05-lab10-o02）。
- 2026-12-17 硬體端併入 H2T-1 核心變體（38faa34..90032da，交接 09d5a63）：只新增 `v2/rtl/h2t/`、`v2/verify/h2t/`、ADR-0032 草稿；有 M-mode 例外、Zicsr、CLINT 和 retirement「trace v1」格式（範例在 `v2/verify/h2t/example/`）。這不是 A3 的目標描述檔，H2 與釘選目標都沒變（C08／B9 週期數在 h2 和 h2t 相同）。可選的後續：用 Spike 對 trace v1 做差分（硬體端留給 ecosystem）；目前沒有任何 ACCEPTANCE 列需要它。

### B. 等 owner

| 列 | 缺什麼 |
|---|---|
| REL01 | 已完成：2026-12-19 PASS（k9-release-profile-20261219T170306Z-941d1fb0，含新跑 K4_75 實板 17/17）。 |
| REL04 | 最終發行包要等其他必驗列全部 PASS 才能切 |
| REL03 | candidate 驗證要等全部 E 列 PASS |

### C. ecosystem 可以自己做的小項目（非必要）

1. 每次硬體端有新提交，重跑發行預檢，確認沒有 `UNKNOWN_TARGET_RECEIPT` 或 hash 錯誤。

## 最近完成（給接手者參考）

- 2026-12-21：O07／G10b 獨立重算（tests/run_g10b_audit.py，evidence/k5-g10b-audit-20261221T111136Z-1d95988b）：48 組比值與 CI、G10b-R／J 判定都和硬體一致。準確率重算也一致（Codex d71acfa，evidence/k5-g10b-accuracy-20261221T123512Z-29503649）。G10b-X 與主要格配對上板已完成（2026-12-21，evidence/k8-g10b-board-20261221，稽核 k8-g10b-board-audit-20261221T130748Z-0c4e47f1）：G10b-X 0 不一致；配對 L2 與 SIM 相同。O07 與 LAB11 已改為 PASS（2026-12-21，開銷稽核 k8-lab11-overhead-audit-20261221T141803Z-cf7cb45b）；FINAL_REPORT 修改已由 owner 核准（REL05，owner-approval-20261221-rel05-o07-lab11）。
- 2026-12-22：安全審查由 Claude 自己寫測試完成（evidence/k5-relay-security-review-20261222，7 項發現全部修正，新版 agent 尚未上板）。下次上板改用 `tests/board_relay.py --bootstrap` 印出的啟動指令。Studio G10b 頁完成（k6-studio-g10b-20261222T062456Z-4b53285a）。
- 2026-12-22：預備工具。INT05：`tests/audit_g9_signoff.py --profile`（g9-so2 已重現；h2c 的 profile 等硬體凍結 meta.json 後才填，已知差異見檔內註解）。LAB04：`tests/lab04_registered.py`，REGISTRATION 欄位等登記核准後再填。兩者都在等硬體端回覆。
- 2026-12-20：Codex bafd18c 中繼輸入處理（PUT 411／400／413／500、64 MiB 上限、截斷上傳不覆寫、格式錯的工作 exit 2；ADR 0044）。Claude 重跑 37 項測試通過。新代理 3bb3b632 已在 2026-12-20 第三次上板使用（evidence/k8-board-session-20261220b）。
- 2026-12-20：owner 核准 FINAL_REPORT 一致性修正（owner-approval-20261220-rel05-consistency）。
- 2026-12-17：H2 DSE 歷史和原始紀錄核對（ADR 0036，k8-h2-dse-history-20261217T074905Z-f7dfccb7），第一次 22 項中 20 項一致；k5 那處是硬體端筆記寫錯（已在 dd950df 更正），1,483 那處是我的稽核漏讀進行中數字；改正後對 dd950df 重跑（k8-h2-dse-history-20261217T075717Z-983208fb）24 項全部一致；LAB12 改為 PASS。FINAL_REPORT 已更新為 72／8 並經 owner 核准（owner-approval-20261217-rel05-lab12）。
- 2026-12-17：G9 E44 與 E45 獨立稽核通過（ADR 0035，k8-g9-e44-e45-audit-20261217T073817Z-04526e88），9 個負控制都被拒絕。
- 2026-12-17：owner 確認後先把 scenario-a-clean 裡沒進 main 的 12/04 紀錄 f0d6acc9 複製到 `E:/Codex/fault-v-evidence-archive/`（附 sha256 清單），再刪 6 個舊工作樹（fault-v-release-289a93b、.tooling 的 release-7d2f77b／scenario-a-clean／scenario-a-stable-clean、fault-v-rel02-delta、fault-v-rel02-review），review 分支保留。
- 2026-12-17：owner 確認後刪除 8 個已合入或未使用的工作樹（wt-o01、o05、o06、g9so、rel01、o06rtl、h2e4x、o01acc），分支保留。

- O06：串流 head 已在固定版本的 v1 RTL 上跑過，4 個模型、每個 2 次開機都與凍結 oracle 一致（o06-rtl-20261217T015733Z-b241ea01）。

- G9 E41 與 E43：獨立稽核通過（ADR 0033，k8-g9-gate-audit-20261217T020054Z-7cf09b6c），電遷移上限取自 PDK 規則檔、線寬取自最終 DEF。

- O01：16 個保留驗證套件已納入 accurate 範圍（ADR 0034，綁定 o01-holdout-20261213-01 收據雜湊）。
- REL01：`run_release_profile.py --board` 已可從乾淨 checkout 跑新的實板並離線重審（4e071c1），只做離線驗證；（後續：2026-12-19 已完成實板，REL01 PASS）

- OS03：FaultOS sequencer 初始化檢查（f40317c），RTL 與實板都驗證（k7-v2-os-seq-20261213T123906Z-cd6cafb4、k7-v2-board-20261213T132744Z-404e3776）。
- 第四次實板：16 個標準案例加 HAL 全過，離線重審 k7-v2-board-reaudit-20261213T132923Z-82c887cc。
- 選配 O01、O05、O06、O08 PASS；O02、O03 依原始碼稽核拒絕（k9-optional-capabilities-20261213T130237Z；後續：O02 於 2026-12-18 改 PASS，O04 改 REJECTED_OPTIONAL）。FINAL_REPORT 已由 owner 核准（owner-approval-20261213-rel05-optional）。
