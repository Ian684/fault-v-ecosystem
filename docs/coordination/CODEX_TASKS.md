# 交接給 Codex 的剩餘任務

最後更新：2026-12-23，分支基準 main（2026-12-23 由 owner 核准推到公開倉庫 Ian684/fault-v-ecosystem）。這份文件由 Claude 維護，每完成一項就更新。較早的完成紀錄在 [CODEX_TASKS_ARCHIVE_2026-12.md](CODEX_TASKS_ARCHIVE_2026-12.md)。

## 現況

- 驗收矩陣：80 項必驗全部 PASS；8 項選配 6 PASS（O01、O02、O05、O06、O07、O08）、2 REJECTED_OPTIONAL（O03、O04）。
- 生態系狀態 `ECOSYSTEM_COMPLETE`：發行檢查 `RELEASE_CANDIDATE`、沒有阻擋，owner 已作見證並核准最終報告。程式不檢查「沒有未解的 High 錯誤」這個條件；硬體端判為 High 的計數錯誤已由換韌體解決（ADR 0058）。
- 2.0 目標兩個都是 ACTIVE：預設 `fv2-pynq-k4_75`，選用 `fv2-pynq-h2t-k4_62`，韌體都是 `adf656b`（ADR 0058）。
- 實板：最近一次是 2026-12-23 深夜的軸承異常警報（ADR 0061），做完已清除。之前是同日晚上的新韌體重跑（K4_75 17 個、h2t 20 個、控制測試，ADR 0058）和 REL01 的 K4_75 17 個案例（ADR 0044 中繼）。做完已清除，伺服器停止，金鑰刪除。

## 規則（不可違反）

- 沒有 owner 當次同意，不 push、不做任何遠端 git。倉庫是公開的，提交前確認沒有不該公開的內容。commit 用明確的 `git add <paths>`，trailer `Co-Authored-By: Codex gpt-6.3-astra`。
- 硬體 repo `E:/Codex/Fault_V2_Diamond/fault-v` 只讀，用 `git -C ... show <commit>:<path>`；資料夾 `E:/Codex/Fault_V2_Diamond/data` 可直接讀。
- evidence 只增不刪，失敗紀錄要保留。被測實作不可當自己的 oracle。
- 已 PASS 的列不改狀態。改 `FINAL_REPORT.md` 前要 owner 核准，核准存成 `evidence/owner-approval-<date>-rel05-<tag>/`（before/approved/after-rel05 + receipt.json），再更新 REL05。
- 驗證過的變更要同步 STATUS.md（繁中）、ACCEPTANCE.csv、ADR、`docs/coordination/HANDOFF.md`。AI 審查記為 AI tool，不是 human reviewer。
- 上板、sudo、資格判定、不可逆操作先問 owner。不可替 owner 輸入密碼。
- 目前釘選：2.0 兩個目標 @ `adf656b`（目標檔在 `ea5d701`，兩者 ACTIVE）、v1 `78ac5daf`。

## 常用指令

```
PY=.tooling/fault-cc-env/Scripts/python.exe
$PY -B tests/run_unit_tests.py                      # 每個模組一個行程，685 項約 50 秒（E: 是外接 USB 硬碟，忙的時候會慢很多）
$PY -I -B tests/test_g10b_board_audit.py            # 上面會跳過的 8 項 G10b 演練，約 1 分鐘
$PY -B fv.py lab release-check --target fv1-asic-core --spec "C:/Users/anton/.codex/codex-remote-attachments/01a23afa-ff95-7a93-805d-af736ba3cc3a/D8CCF077-C251-400C-80DC-34CD29200429/2-Fault-V_Ecosystem_Codex_Development_Spec.md"
../Fault_V2_Diamond/venv/Scripts/python.exe -B tests/audit_g10_board.py ...   # 需 scipy 的稽核用硬體 venv
```

乾淨 checkout 發行流程（ADR 0055，約 5 分鐘，不碰板子）：先 `git clone -q --shared --no-checkout E:/Codex/fault-v-ecosystem <C: 上的新資料夾>`，
在裡面 `git checkout -q --detach <commit>`（約 25 秒；放在 E: 要很多分鐘），再跑
`.tooling/fault-debug-env/Scripts/python.exe -B tests/run_release_profile.py --checkout <那個資料夾> --hardware ../Fault_V2_Diamond/fault-v --vivado D:/Xilinx/Vivado/2022.2/bin --spec <spec>`。
改了 `fault_v_job.h`、排程器或 FaultOS 範例，要先在 WSL 跑 `tests/run_v1_timed.py --faultos`，把新的 run ID 寫進 `OS_RTL`。

## 剩下的任務

### A. LAB04 和 INT05（2026-12-23 完成）

`contracts/lab04_registration.json` 和 `contracts/lab04_extension.json` 的 `locked_files` 不能再改：`--verify` 會核對雜湊，改了就無法重驗。要改比較方式就寫新的登記。

硬體端 2026-12-23 的狀態：H2C 已凍結（ADR-0039，標籤 `h2c-so3-ws3-20261223`）。因為用了 OpenRAM，不能直接送件。韌體的取樣計數修好了，兩份 2.0 目標檔在 `ea5d701` 重新發出（韌體 `adf656b`），我們已換過來並全部重跑（ADR 0058）。新版韌體已由硬體端在板上測過，兩個目標各 33 個工作都通過（`0b7a92d`）。

**H2C 若再改版**：改 `tests/audit_h2c_signoff.py` 和 `tests/audit_h2c_wrapper.py` 開頭的常數（commit、收據名稱、封存路徑），各跑一次，各不到一分鐘。每個數字都從原始報告、網表和版圖重算，改過的輸入必須全部被拒絕。對照用的舊文字對不上新報告時，程式會說是哪一個。

處理任何硬體提交前，先核對 `contracts/target.lock.json` 的全部目標、兩份 2.0 描述檔和 `contracts/h2_identity.lock.json` 的釘選路徑是否被動到。若硬體端重新簽核出新的 GDS／網表，要重做稽核、更新 `contracts/h2_identity.lock.json` 並再問 owner（ADR 0032）。

### B. 等 owner

生態系已結案（`ECOSYSTEM_COMPLETE`，2026-12-23）。下面只有之後才會用到的事：

- 之後的 push、tag、GitHub release：每次都要 owner 核准。
- 之後若有新的實板執行寫進驗收表，見證會再次過期：用 `tests/make_board_attestation.py` 的 `draft`、`record` 重作。任何人都不可代 owner 填答案。
- 之後若改 `FINAL_REPORT.md`，要重新核准，再用 `tests/run_local_release_snapshot.py --expect RELEASE_CANDIDATE` 重做發行包。
- 下一次上板的同意。中繼 agent 用 `tests/board_relay.py --bootstrap` 印出的指令啟動。

線上展示已公開（<https://ian684.github.io/fault-v-ecosystem/>，owner 2026-12-24 同意）。推送 `main` 並通過測試後，`test.yml` 的 `site` 會自動更新網站，所以核准推送時要知道網站也會跟著變。檢查用 `node tests/run_studio_site.cjs PYTHON BROWSER https://ian684.github.io/fault-v-ecosystem/`（ADR 0061）。

### C. ecosystem 可以自己做的小項目（非必要）

1. 每次硬體端有新提交，重跑發行預檢，確認沒有 `UNKNOWN_TARGET_RECEIPT` 或 hash 錯誤。
2. 改過 `packages/fault-cc` 或 `packages/fault-sim` 之後，跑三支隨機測試（RUNBOOK「Random tests」）。改過發行關卡之後，跑 `tests/mutate_refusals.py`（RUNBOOK「After a change of a gate」）。
3. 下次修訂 `packages/fault-sdk/v2_board_run.py`（要 owner 核准新的雜湊）時一併處理：manifest 沒有 `results` 時會直接丟出 `KeyError`。

## 最近完成

- 2026-12-23：結案後的五項：CI 與安裝、`fv cc import`（ADR 0059）、`fv v2 time`（ADR 0060）、`fv v2 check` 與 `flow.html`、線上展示（ADR 0061）。`tests/run_v2_timed.py`、`tests/rtl/tb_v2_timed.svh`、`packages/fault-sim/v2_timed.py` 的雜湊在收據裡，改了要重跑兩個目標的 RTL 比對。
- 2026-12-23：第二次完整掃描，另外從 GitHub 下載一份測試。修正只在全新下載時出現的錯誤（多層輸出資料夾、沒有 `.tooling`、缺套件時單元測試失敗），重寫 README，補上 `evidence/` 內容的授權說明。以後改 README 的指令或輸出資料夾，請在全新的 clone 裡跑一次。
- 2026-12-23：兩個 2.0 目標換成修好的韌體 `adf656b`，模擬、證明、上板全部重跑（ADR 0058）。下次換釘選的順序：複製目標檔並設為 `APPROVED_STAGED`、重跑模擬、把新 run ID 寫進 `tests/run_v2_board.py`、`tests/dry_v2_board.py` 離線演練、上板、改成 ACTIVE、更新驗收表和 CLAIMS、提交後才跑 REL01 profile。大量 RTL 模擬請在 C: 的副本上跑。
- 2026-12-23：owner 的實板見證、REL03、REL04 通過，發行檢查判定為候選。`tests/run_release_preflight.py`、`tests/rehearse_release.py` 和 Studio 的發行檢查現在也能處理沒有未完成項目的狀態。
- 2026-12-23：LAB04 正式比較和 INT05 通過（ADR 0052），B0 到 B2 和六種基準的實板執行（ADR 0057）。報告是 `docs/acceptance/LAB04_REPORT.md`，重跑硬體端稽核的工具是 `tests/check_lab04_audit.py`。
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
