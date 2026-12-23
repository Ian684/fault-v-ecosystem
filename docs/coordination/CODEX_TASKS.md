# 交接給 Codex 的剩餘任務

最後更新：2026-12-23，分支基準 main（本機，沒有 remote）。這份文件由 Claude 維護，每完成一項就更新。較早的完成紀錄在 [CODEX_TASKS_ARCHIVE_2026-12.md](CODEX_TASKS_ARCHIVE_2026-12.md)。

## 現況

- 驗收矩陣：80 項必驗 76 PASS、4 PARTIAL（LAB04、INT05、REL03、REL04）；8 項選配 6 PASS（O01、O02、O05、O06、O07、O08）、2 REJECTED_OPTIONAL（O03、O04）。
- 發行預檢 `RELEASE_BLOCKED`，沒有收據錯誤；阻擋是上面 4 項加外部輸入 `board`（實板見證）。每一項在等誰，加 `--explain` 就會列出，文字來自 ACCEPTANCE.csv 該列 limitations 結尾的「Waiting on:」。
- 2.0 目標兩個都是 ACTIVE：預設 `fv2-pynq-k4_75` @ `f7272017`，選用 `fv2-pynq-h2t-k4_62` @ `80e8693`（ADR 0045）。
- 實板：最近一次是 2026-12-21 的 G10b（ADR 0044 中繼），做完已清除、中繼停止、金鑰刪除。

## 規則（不可違反）

- 不 push、不做任何遠端 git。commit 用明確的 `git add <paths>`，trailer `Co-Authored-By: Codex gpt-6.3-astra`。
- 硬體 repo `E:/Codex/Fault_V2_Diamond/fault-v` 只讀，用 `git -C ... show <commit>:<path>`；資料夾 `E:/Codex/Fault_V2_Diamond/data` 可直接讀。
- evidence 只增不刪，失敗紀錄要保留。被測實作不可當自己的 oracle。
- 已 PASS 的列不改狀態。改 `FINAL_REPORT.md` 前要 owner 核准，核准存成 `evidence/owner-approval-<date>-rel05-<tag>/`（before/approved/after-rel05 + receipt.json），再更新 REL05。
- 驗證過的變更要同步 STATUS.md（繁中）、ACCEPTANCE.csv、ADR、`docs/coordination/HANDOFF.md`。AI 審查記為 AI tool，不是 human reviewer。
- 上板、sudo、資格判定、不可逆操作先問 owner。不可替 owner 輸入密碼。
- 目前釘選：2.0 預設 k4_75 @ `f7272017`、選用 h2t-k4_62 @ `80e8693`（兩者 ACTIVE）、v1 `78ac5daf`。硬體端已發出新版，見 A 節。

## 常用指令

```
PY=.tooling/fault-cc-env/Scripts/python.exe
$PY -B tests/run_unit_tests.py                      # 每個模組一個行程，620 項約 45 秒
$PY -I -B tests/test_g10b_board_audit.py            # 上面會跳過的 8 項 G10b 演練，約 1 分鐘
$PY -B fv.py lab release-check --target fv1-asic-core --spec "C:/Users/anton/.codex/codex-remote-attachments/01a23afa-ff95-7a93-805d-af736ba3cc3a/D8CCF077-C251-400C-80DC-34CD29200429/2-Fault-V_Ecosystem_Codex_Development_Spec.md"
../Fault_V2_Diamond/venv/Scripts/python.exe -B tests/audit_g10_board.py ...   # 需 scipy 的稽核用硬體 venv
```

乾淨 checkout 發行流程（ADR 0055，約 5 分鐘，不碰板子）：先 `git clone -q --shared --no-checkout E:/Codex/fault-v-ecosystem <C: 上的新資料夾>`，
在裡面 `git checkout -q --detach <commit>`（約 25 秒；放在 E: 要很多分鐘），再跑
`.tooling/fault-debug-env/Scripts/python.exe -B tests/run_release_profile.py --checkout <那個資料夾> --hardware ../Fault_V2_Diamond/fault-v --vivado D:/Xilinx/Vivado/2022.2/bin --spec <spec>`。
改了 `fault_v_job.h`、排程器或 FaultOS 範例，要先在 WSL 跑 `tests/run_v1_timed.py --faultos`，把新的 run ID 寫進 `OS_RTL`。

## 剩下的任務

### A. LAB04 和 INT05

| 列 | 缺什麼 | 收到後要做的事 |
|---|---|---|
| LAB04 | owner 核准登記，照登記跑完，硬體端稽核（ADR 0038、0052） | 草稿是 `contracts/lab04_registration.json`，說明在 [ADR 0052](../adr/0052-lab04-registration.md)。它鎖住 `locked_files` 裡每個檔案的雜湊：改了任何一個，就要重新產生合約、重新問 owner。owner 說「核准」後，把原話存成 `evidence/owner-approval-<date>-lab04-registration/receipt.json`（欄位照 `owner-approval-20261222-attestation-format`，另加 `approves_registration_sha256`），再到 WSL 跑 `tests/run_lab04_registered.py --run`（約 1.5 小時，中斷後可接著跑）。跑完把收據資料夾和 commit 告訴硬體端，由它用自己的參考模型和統計程式稽核。核准前不可打開 PTB-XL fold 10，程式也會拒絕 |
| INT05 | 只剩 LAB04 的外部 core 正式比較 | H2C 已定案（核心 so3、外框 ws3，硬體 `5d0c8d7`），兩支稽核都通過（ADR 0053、0056）。沒有另外的 H2C 設計探索；這一列的 DSE 是 G7 的 13 組登記設定、G9 E44 的版圖比較和 LAB12 的佈線歷史 |

硬體端 2026-12-23 的狀態：H2C 已凍結（ADR-0039，標籤 `h2c-so3-ws3-20261223`）。因為用了 OpenRAM，不能直接送件。韌體的取樣計數修好了，兩份 2.0 目標檔在 `ea5d701` 重新發出（韌體 `adf656b`），雜湊已核對，我們的釘選還沒換。硬體端正在用 PYNQ-Z2 測新版韌體，它通知做完之前這邊不要碰板子。

**H2C 若再改版**：改 `tests/audit_h2c_signoff.py` 和 `tests/audit_h2c_wrapper.py` 開頭的常數（commit、收據名稱、封存路徑），各跑一次，各不到一分鐘。每個數字都從原始報告、網表和版圖重算，改過的輸入必須全部被拒絕。對照用的舊文字對不上新報告時，程式會說是哪一個。

處理任何硬體提交前，先核對 `contracts/target.lock.json` 的全部目標、兩份 2.0 描述檔和 `contracts/h2_identity.lock.json` 的釘選路徑是否被動到。若硬體端重新簽核出新的 GDS／網表，要重做稽核、更新 `contracts/h2_identity.lock.json` 並再問 owner（ADR 0032）。

### B. 等 owner

- LAB04 登記的核准（三項提案在 ADR 0052 最後一節，核准就是一起接受）。
- 要不要把 2.0 的釘選換成新版韌體（`ea5d701` 的兩份目標檔）。建議先不換：現有的實板證據綁在舊版，等下一次上板前再換。
- 實板見證的回答（ADR 0047）。格式已核准（`owner-approval-20261222-attestation-format`），改題目或欄位就要重新核准。最後一次上板之後，用 `tests/make_board_attestation.py draft` 產生清單給 owner 看完，再請 owner 回答五題、寫一句陳述、附設備紀錄。owner 2026-12-22 先答過五題「是」（`owner-answers-20261222-board-attestation-early`），那份不能拿來用，要重新問。任何人都不可代 owner 填答案。
- REL03（candidate 驗證）與 REL04（最終發行包）要等其他必驗列 PASS，最後一次 REL05 由 owner 核准。
- 下一次上板的同意。新版中繼 agent 還沒在板上跑過，要用 `tests/board_relay.py --bootstrap` 印出的指令啟動。

### C. ecosystem 可以自己做的小項目（非必要）

1. 每次硬體端有新提交，重跑發行預檢，確認沒有 `UNKNOWN_TARGET_RECEIPT` 或 hash 錯誤。
2. 改過 `packages/fault-cc` 或 `packages/fault-sim` 之後，跑三支隨機測試（RUNBOOK「Random tests」）。改過發行關卡之後，跑 `tests/mutate_refusals.py`（RUNBOOK「After a change of a gate」）。
3. 下次修訂 `packages/fault-sdk/v2_board_run.py`（要 owner 核准新的雜湊）時一併處理：manifest 沒有 `results` 時會直接丟出 `KeyError`。

## 最近完成

- 2026-12-23：H2C 定案版的稽核 `tests/audit_h2c_wrapper.py`，直接讀網表和版圖的 `tests/layout_compare.py`（ADR 0056）。
- 2026-12-23：發行流程修好，乾淨複本約 5 分鐘跑完（ADR 0055）；FaultOS 範例用現在的驅動在 RTL 上重跑過。
- 2026-12-23：1.0 的 DOT4 引擎後端 `fv cc compile --backend engine`、`fv cc run`、FaultSim 的時鐘（ADR 0054）；FaultStudio 加上引擎後端、兩個 2.0 板子的週期和證明按鈕。
- 2026-12-23：模擬器、除錯器、韌體檢查、編譯器讀檔、Studio 建置的每個拒絕條件都有測試，RUNBOOK 有每個模組的指令。
- 2026-12-23：LAB04 登記草稿、鎖定的執行與稽核程式 `tests/run_lab04_registered.py`（ADR 0052）；H2C 核心簽核 so3 的稽核 `tests/audit_h2c_signoff.py`（ADR 0053），取代 `audit_g9_signoff.py` 裡預備的 h2c profile。
- 2026-12-22：`fv v2 prove`（ADR 0051）與它的隨機測試 `tests/fuzz_prove_v2.py`。
- 2026-12-22：八個套件掃描與修正（[ADR 0049](../adr/0049-random-tests-and-package-scan.md)）：`tests/fuzz_compiler.py`、`tests/fuzz_simulator.py`、`tests/test_cli_malformed.py`、`tests/test_studio_jobs.py`。Studio 瀏覽器檢查一次跑一組就好，三組同時跑會超時。
- 2026-12-22：LAB04 心電圖試跑 `tests/run_lab04_ecg.py`、合成 `tests/run_lab04_synth.py`（[ADR 0048](../adr/0048-lab04-ecg-pilot.md)），INT05 稽核的 h2c profile。
- 2026-12-22：見證清單會追到重新審核讀過的實板執行（補上 2026-12-13 那次），並列出日期、內容與同意依據；新的實板執行若收據寫法不同，要在 `tests/make_board_attestation.py` 的 `KNOWN` 加中文說明。
- 2026-12-22：實板見證格式與檢查 `packages/fault-lab/board_attestation.py`、`tests/make_board_attestation.py`；發行演練 `tests/rehearse_release.py`（在 WSL 跑）；中繼演練 `tests/rehearse_board_relay.py`；Studio 發行進度與展示頁 2.0 結果，`tests/run_studio_release.cjs`；`ARCHITECTURE.md`；STATUS.md 精簡，舊文在 `STATUS_ARCHIVE_2026-12.md`。
- 2026-12-22：九項整理。test_os_seq 偶發失敗修正；中繼金鑰檔只限本人可讀；換行統一成 LF；共用統計模組 `packages/fault-lab/paired_stats.py`（`tests/test_paired_stats.py` 用舊收據的原始紀錄驗證）；發行預檢 `--explain`；Studio G10b 混淆矩陣；無障礙檢查 `tests/run_studio_a11y.cjs`；操作錄影 `tests/record_studio_scenario_d.cjs`；本文件與 HANDOFF.md 歸檔。
- 2026-12-22：中繼安全審查（evidence/k5-relay-security-review-20261222；測試數更正在 evidence/k5-relay-security-correction-20261222）、Studio G10b 頁、INT05／LAB04 稽核預備工具。
- 2026-12-21：O07 與 LAB11 改為 PASS，FINAL_REPORT 已由 owner 核准（owner-approval-20261221-rel05-o07-lab11）。

## Found on 2026-12-22 after the package scan

Fixed: `release_check.py` could not be loaded by its path since f435625 (missing `board_attestation`), so
`tests/make_board_session.py` and the second target in `tests/run_v2_board.py` stopped before any board step. The full
suite hid it, because another test module had already added the folder. `run_package_checks.py` allowed the whole suite
60 s while it needs 56 to 95 s; the limit is now 300 s.

The five items that were listed here are done, see [ADR 0050](../adr/0050-gate-tests-and-sequencer-model.md): one command
for the unit suite, a faster `release-check`, `FAULT_V_WSL`, a unit test for every refusal of the release gate, and the
review of `v2_bound*` (by execution, `tests/fuzz_v2_bound.py`) and `fault_v_job.h` (our own file, not a copy from the
hardware repository; one defect fixed).
