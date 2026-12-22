# 交接給 Codex 的剩餘任務

最後更新：2026-12-22，分支基準 main（本機，沒有 remote）。這份文件由 Claude 維護，每完成一項就更新。較早的完成紀錄在 [CODEX_TASKS_ARCHIVE_2026-12.md](CODEX_TASKS_ARCHIVE_2026-12.md)。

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

### A. 等硬體端

| 列 | 缺什麼 | 收到後要做的事 |
|---|---|---|
| INT05 | H2C 簽核的 PPA 與 DSE；LAB04 的外部 core 正式比較 | 用硬體凍結的 meta.json 填 `tests/audit_g9_signoff.py` 的 h2c profile，從原始報告重算（不能直接用硬體摘要）。填法見下面「H2C 凍結後怎麼填」 |
| LAB04 | 新的前瞻登記（至少 30 個獨立單位、時間邊界可比）、照登記跑完的原始紀錄（ADR 0038）。要不要配對實板由登記決定，我們的提案是寫明 NOT_RUN | 我們的提案在 [LAB04_REGISTRATION_INPUT.md](LAB04_REGISTRATION_INPUT.md)。owner 核准登記後填 `tests/lab04_registered.py` 的 REGISTRATION，再跑稽核。登記核准前不可打開 PTB-XL fold 10 |

硬體端 2026-12-20 的估計：P5-3 約 12/24–12/27，P6 晚 0.5–1 天，P8 當天；整體約 2027 年 1 月上中旬。2026-12-22 已再問 H2C 的檔案格式和 LAB04 登記時程，還沒回覆。50 MHz 不做，各時脈 SRAM 功耗沒有排，會留在限制裡。

**H2C 凍結後怎麼填**（`tests/audit_g9_signoff.py` 的 `PROFILES["h2c"]`，沒填完會拒絕執行）：

| 欄位 | 填什麼 |
|---|---|
| `pin`、`so`、`tag`、`wsl` | 凍結的 commit、Git 裡的凍結資料夾、標籤、WSL 上的封存資料夾 |
| `meta_sha` | Git 裡 meta.json 的 SHA-256 |
| `report_sha` | 六份時序報告的 SHA-256，第一次看到時記下 |
| `documents` | 硬體端的報告與 ADR 路徑 |
| `large_artifacts` | `large_artifacts.sha256` 的行數 |
| `lvs_bad`、`setup_ns`、`hold_ns`、`ir_mV`、`pvt` | 硬體端報告寫的數值，稽核會從原始報告重算並比對 |
| `input_odb` | 凍結的輸入 ODB |

填完先跑 `tests/audit_g9_signoff.py --profile h2c`，再跑 gate 稽核。`tests/audit_g9_e44_e45.py` 的功耗部分只認得 G9 的報告，要照 H2C 的格式改。`tests/audit_g9_gate.py` 和 `tests/audit_g9_e44_e45.py` 沒有參數，加 `--help` 也會直接開始跑。

硬體端交接檔：`v2/asic/h2/G9_ROUTING_HANDOVER.md`（硬體 repo）。處理任何硬體提交前，先核對 `contracts/target.lock.json` 的全部目標、兩份 2.0 描述檔和 `contracts/h2_identity.lock.json` 的釘選路徑是否被動到。若硬體端重新簽核出新的 GDS／網表，要重做稽核、更新 `contracts/h2_identity.lock.json` 並再問 owner（ADR 0032）。

### B. 等 owner

- LAB04 登記的核准。
- 實板見證的回答（ADR 0047）。格式已核准（`owner-approval-20261222-attestation-format`），改題目或欄位就要重新核准。最後一次上板之後，用 `tests/make_board_attestation.py draft` 產生清單給 owner 看完，再請 owner 回答五題、寫一句陳述、附設備紀錄。owner 2026-12-22 先答過五題「是」（`owner-answers-20261222-board-attestation-early`），那份不能拿來用，要重新問。任何人都不可代 owner 填答案。
- REL03（candidate 驗證）與 REL04（最終發行包）要等其他必驗列 PASS，最後一次 REL05 由 owner 核准。
- 下一次上板的同意。新版中繼 agent 還沒在板上跑過，要用 `tests/board_relay.py --bootstrap` 印出的指令啟動。

### C. ecosystem 可以自己做的小項目（非必要）

1. 每次硬體端有新提交，重跑發行預檢，確認沒有 `UNKNOWN_TARGET_RECEIPT` 或 hash 錯誤。
2. 改過 `packages/fault-cc` 或 `packages/fault-sim` 之後，跑兩支隨機測試（RUNBOOK「Random tests」）。
3. 下次修訂 `packages/fault-sdk/v2_board_run.py`（要 owner 核准新的雜湊）時一併處理：manifest 沒有 `results` 時會直接丟出 `KeyError`。

## 最近完成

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

Not started, in this order:
1. One command that runs every `tests/test_*.py` module in its own process, several at a time: about 20 to 27 s instead
   of 95 s, and it finds modules that pass only because another one ran first. Use it in RUNBOOK and README.
2. `release-check` takes about a minute when the evidence files are not in the Windows cache (3 s when they are).
   Measure whether reading them in several threads helps before changing it.
3. The WSL name `Ubuntu-D` is fixed in `fv.py`, `build_soc.py` and `build_smoke.py`; another PC cannot build with them.
4. Remove single refusals from `release_check.py` in a scratch copy and see whether a unit test fails for each.
5. `v2_bound*` and `fault_v_job.h` (copied from the hardware repository) have not been reviewed.
