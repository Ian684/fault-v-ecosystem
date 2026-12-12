# Independent delta review 2: main cec1354..175b0dd

Reviewer: independent subagent. Read-only on tracked files; this folder is the only output. No network, no board,
no push. Range: `git log cec1354..main`, 16 commits, head `175b0dd3feebf1c51035df33a16fe23c00a37654`.
Prior row reviews read and not repeated: `evidence/k5-os03-review-20261210`, `evidence/k5-lab06-v2-scope-review-*`,
`evidence/k5-int07-sdk07-review-20261211`.

## What I ran and checked (raw evidence, not the implementation's own verdicts)

| Check | Result |
| --- | --- |
| Host suite `python -B -m unittest discover -s tests -p "test_*.py"` | 87 tests, OK, 12 skipped (POSIX-only runner tests, one symlink test) |
| Runner POSIX tests in WSL Ubuntu-D, `tests.test_v2_board_runner` | 11 tests, OK (includes the 4 new lock/deadline tests) |
| `fv.py lab release-check --target fv1-asic-core` | exit 1, `RELEASE_BLOCKED`, E 71 PASS / 9 PARTIAL, O 8 NOT_RUN, 306 receipts verified; blockers are the 9 PARTIAL rows plus `board` and `h2`. Recount from ACCEPTANCE.csv per module equals the FINAL_REPORT table (8,8,8,6,8,6,5,8/4,6,6/2,2/3) |
| sha256 of every receipt in `artifact_hashes` of the 9 rows changed in range (SDK07, OS03, LAB06, INT04, INT07, REL01, REL02, REL03, REL05), and every file in each receipt's `files_sha256`/`logs_sha256` | all match, none missing |
| Independent copy of board JSONL: `E:/Codex/board-archive-20261211/var-lib-fv2-board-receipts.tar.gz` (the root-owned `/var/lib/fv2-board` receipts, archived before deletion; tar sha256 547950c9... matches CLEANUP.md) | all 28 JSONL byte-identical to the repo copies in 011249Z (16), 011901Z, 011718Z, 012758Z (5), 013253Z (5) |
| Archive hashes in `k9-v2-board-cleanup-20261211` (`board-home-BC.tar.gz`, `board-files.sha256`) | match; `board-files.sha256` has 1169 lines as stated |
| Raw `k8-v2-board-controls-20261211T013253Z-c65a8ccb/*.jsonl` | reset_boundary: both boots 50 words read, OUT_COUNT 65 (13 hops x 5), consumed 288, pushed 384, first header 0xF2000000. Both boots equal the first 50 words of the normal board run `011249Z/pu3_gap.jsonl` (whose word 50 is 0xF200000A), so no hop 10-12 word survived the reset. deadline: identity 19:29:03.920 to end 19:31:03.931 (120.0 s), `deadline after 81 results`, no boot event. lock: `lock_held`, `rejected: file access failed`, `rc=2`. normal-* runs: 81 words, both boots, ok=true |
| Raw identity in all 17 case JSONL of 011249Z and 011901Z vs receipt `identity` | equal; 2 boots each; all end ok=true |
| OS03 `sources_sha256` in `k7-v2-os-seq-20261210T155836Z-b7997d68` vs a2ee7d0 and current main | equal for all 6 files; 9 mutants, all `detected: true` |
| REL01/REL03 numbers quoted (82/82 tests, 25 rejected controls) | match `k9-release-profile-20261210T160308Z-b283ea4f` and `k9-release-preflight-20261210T160213Z-d8722825` |
| Owner approval copies: diff approved vs after-update | see section "Owner approval records" |
| `FINAL_REPORT.md` bytes vs approvals | main = b28ea11c... = `owner-approval-20261211-rel05-int07-sdk07/FINAL_REPORT.after-rel05.md`; 83e319e = 8b2d2f6b... = its approved copy |
| Runner source sha256 at main | f4f2d16b969fd740731032d968306434ac8bf49b7063131fd83706ac71d47f64 (matches ADR 0024); 3c6af13f at every commit b2450c0..deb5682; `eol=lf` in .gitattributes, so the hash is stable on Windows checkouts |
| Crafted receipts through `pass_receipt_issue` (scratch script, nothing committed) | see M1 |

## Findings

### High
None. No row in range is a false PASS, and no evidence file is wrong: all hashes match and the board JSONL equal an
independent root-side copy.

### Medium

**M1. The 2.0 control-receipt rule in release-check is keyed on field names; it skips the identity requirement for
any fv2 board receipt that drops `cases` and adds `control`, and it does not enforce the follow-up run it claims to.**
- Where: `packages/fault-lab/release_check.py:97-112`; claim in the comment at :99-101, `STATUS.md:3`
  ("每個控制與其後續執行都 PASS"), and the 622644a message ("PASS for every control and its follow-up run").
- What is wrong:
  1. Branch selection is `"cases" not in receipt and ("control" in receipt or "controls" in receipt)`. A normal board
     receipt whose case has identity 0 returns `INVALID_PHYSICAL_PROVENANCE`; the same receipt with `cases` removed
     and `"control": null, "verdict": "PASS"` returns `None` (accepted). Renaming `cases` to `controls` with
     `{"verdict": "PASS"}` and no `after` is also accepted.
  2. `after` is checked only `if "after" in item`. The single-control form (`{"control": receipt}`) never has a
     follow-up, and the unit test `single control` asserts that this passes. So "every control and its follow-up run"
     is not what the check does.
  3. Raw JSONL is "any file ending in .jsonl" (`notes.jsonl` passes), not one per control.
  4. Neither control receipt (`k8-v2-board-bitstream-negative-...011718Z`, `k8-v2-board-controls-...013253Z`) carries
     `hardware_commit` or `contract_sha256`, so the `STALE_TARGET_RECEIPT` test below the branch can never fire for
     them (a control receipt with a wrong `hardware_commit` is caught, one with none is not).
  5. `runner_sha256` is any 64-character string (`"0"*64` passes); nothing binds it to a reviewed runner. The same is
     true of the pre-existing `cases` branch.
- Evidence: scratch probe, outputs: normal with identity 0 -> INVALID; cases removed + control:null -> None;
  cases renamed to controls without after -> None; unrelated jsonl name -> None; control with wrong hardware_commit ->
  STALE_TARGET_RECEIPT; without hardware_commit -> None.
- Impact now: none on the ledger. Only the two real control receipts take this branch, and their JSONL equal the
  board-side archive. The risk is a future harness bug or edit that writes a control-shaped receipt for an unidentified
  PL run and passes release-check.
- Fix: (a) select the branch by an explicit `"kind": "control"` field and require, per control, either an `identity`
  event in its JSONL or a declared `refused_before_programming: true` whose JSONL is exactly begin/end;
  (b) require `after` for every entry of `controls`, and for the single form require `after_run_id` naming a
  `cases` receipt that is in the same row; (c) require `{control}.jsonl` (or a declared file) per control;
  (d) require `hardware_commit` and `contract_sha256` on every fv2 BOARD_MEASURED receipt; (e) check
  `board.runner_sha256` against a reviewed allow-list (for example a `reviewed_runners` list in
  `contracts/target.lock.json`: 69d358c6, 3c6af13f). Add the crafted cases above as unit tests.
- Until fixed, `STATUS.md:3` wording must change to: "release-check 新增 2.0 實板控制收據的規則（需 64 字元 runner 雜湊、至少一個原始 JSONL、每個控制的 verdict 為 PASS；有 after 欄位時其後續執行也須 PASS），有單元測試。"

**M2. The host-key pin is claimed for the whole third board session; it applied only from the controls run on.**
- Where: `docs/adr/0024-v2-board-runs-by-agent.md:47` ("the agent used a new key, with the board host key pinned"
  before listing the 16/16, bitstream and controls runs); `STATUS.md:3` ("第三次上板（owner 安裝改版 runner 3c6af13f，主機金鑰已釘選）跑了：16 個案例再次全過；bitstream 不符時…"); SDK07 limitations ("with pinned ed25519 host key" in the
  transport sentence).
- Evidence: `git show b2450c0:tests/run_v2_board.py` line 39: `KEY = ["-i", ..., "BatchMode=yes", "ConnectTimeout=10"]`,
  no `UserKnownHostsFile` or `StrictHostKeyChecking`. The pin (`tests/v2_board_known_hosts`, `StrictHostKeyChecking=yes`)
  arrives in 653e88c (01:37Z), after 011249Z, 011718Z and 011901Z were produced and committed (b2450c0, 01:19Z). The
  INT07/SDK07 review M3 found the same at 194d0be. The cleanup scripts (`archive.sh`, `delete.sh`, `revoke.sh`,
  `precheck.sh`) do pin explicitly. None of the board receipts records the SSH options or fingerprint.
- Impact: overclaim on the "secrets/SSH safety" part of SDK07. It does not remove the PASS: the harness now pins, the
  controls run and the cleanup were pinned, and the unpinned runs still refused unknown or changed keys under BatchMode.
- Fix, exact wording:
  - ADR 0024 line 47: "The owner installed the revised runner (sha256 3c6af13f…) and the rule; the agent used a new
    key. The 16/16, bitstream-mismatch and restore runs used BatchMode with the WSL user's existing known_hosts entry;
    the board host key was pinned (`tests/v2_board_known_hosts`, StrictHostKeyChecking=yes) from the controls run and
    for the cleanup."
  - SDK07 limitations, first sentence: "Transport: v1 offline UART bundle; 2.0 reviewed root-owned runner 3c6af13f
    behind one NOPASSWD rule, with key auth, BatchMode and no password; the ed25519 host key was pinned from the
    controls run (k8-v2-board-controls-20261211T013253Z-c65a8ccb) and for the cleanup, while the earlier 2026-12-11
    runs relied on BatchMode with the existing known_hosts entry."
  - STATUS.md:3: move "主機金鑰已釘選" after the 16-case run: "…跑了：16 個案例再次全過；…；之後的控制執行與清除都用釘選的主機金鑰。"

### Low

**L1. INT07/SDK07 limitations are stale after 175b0dd.** `docs/acceptance/ACCEPTANCE.csv:24` (SDK07): "Runner hardening
(O_NOFOLLOW lock, specific busy message, quoted remote strings) and lock/deadline unit tests are pending."
`:75` (INT07): "Runner hardening (O_NOFOLLOW lock, quoted remote strings) is pending an owner reinstall." In 175b0dd the
runner change is in source (f4f2d16b), the POSIX lock/deadline tests exist and pass, and the remote-string fix is a
host-side allow-list, not quoting, and needs no reinstall. Suggested wording (both rows): "Runner hardening (O_NOFOLLOW
lock, "board is busy" refusal; runner f4f2d16b, POSIX lock/deadline unit tests) is in source but not installed on the
board; the board evidence above is from runner 3c6af13f. Host scripts allow-list every remote argument (175b0dd)."

**L2. The owner-confirmation caveat for the root-side cleanup is not stated everywhere the cleanup is used.**
It is stated in SDK07 limitations ("owner confirmation, not read back"), ADR 0024:47 ("owner confirmation") and
CLEANUP.md. It is missing in `FINAL_REPORT.md:5` ("上板權限已在當天撤除"), `STATUS.md:3` ("sudo 規則與 runner 由 owner 刪除")
and `docs/coordination/HANDOFF.md:3` ("sudoers rule and runner removed by the owner"). The agent-side part is
verified (key line count 0, login refused with exit 255, local key absent); the root-side part rests on the owner's
"好了". Also `cleanup.log` is a hand-written summary of output, not captured stdout. Wording: FINAL_REPORT:5
"agent 的上板金鑰已在當天撤除（登入被拒）；sudo 規則與 runner 由 owner 刪除（owner 確認，agent 無法讀回）。"; STATUS:3 append
"（owner 確認，agent 無法讀回）"; HANDOFF:3 "sudoers rule and runner removed by the owner (owner confirmation, not read back)".
Changing FINAL_REPORT requires REL05 re-approval.

**L3. FINAL_REPORT (owner-approved b28ea11c) is internally stale in three places.**
- `FINAL_REPORT.md:52` lists "實板層級的 transport 鎖定與自動復原" as untested, while SDK07 PASS rests on a board
  lock-contention refusal and passing runs after a deadline stop. Suggested: "實板層級的自動復原（2.0 實板已測鎖競爭拒絕與逾時停止後的下一次正常執行；沒有自動重試）。"
- `:5` "上板 16/16 通過兩次（ADR 0024）" is now three times (011249Z).
- `:68` REL02 cell still names only the first review (fa9191c) and says "審核之後新增的 2.0 實板與啟用結果尚待獨立複審",
  which the delta review (f6a7c80) and the owner approval `owner-approval-20261210-rel02-final` superseded; the
  Release row at `:31` already says so. The same stale sentence ("Open: results added after the review ... have not
  been independently re-reviewed") is in the REL02 limitations cell (`ACCEPTANCE.csv:78`).
All are understatements, not overclaims; fixing them needs re-approval.

**L4. Board reset-boundary evidence is not reflected in OS03 and CLAIMS.** `ACCEPTANCE.csv:42` (OS03): "Reset
mid-stream was exercised on RTL only." `docs/research/CLAIMS.csv:18` (V2-STREAM-STATE): "The board exercised mid-stream
epochs and reset between boots, not reset mid-stream." The controls run reset the SoC with 15 unread output words and
96 pushed but unconsumed input words (fw2 NN firmware) and is cited by INT07. Suggested OS03 wording: "Reset mid-stream with
unread records was exercised on RTL (three scenarios) and once on the board with the fw2 firmware
(k8-v2-board-controls-20261211T013253Z-c65a8ccb), not with FaultOS." There is no claim row for the 2.0 board controls.

**L5. Host-side `RUNNER_SHA256` derived from source is a byte-identity check, not a "reviewed runner" check.**
`tests/run_v2_board.py:35` hashes the working tree. A dirty or unreviewed local edit becomes the expected hash, and the
receipts record neither the repository commit nor dirty state. Consequences: the 3c6af13f branch of `BUSY_MESSAGE`
(`tests/run_v2_board_controls.py:32`) is reachable only by checking out the old runner source; the INT07/SDK07 ledger
commands (`python -B tests/run_v2_board*.py`) no longer reproduce against a 3c6af13f board at main. Suggested: keep a
pinned `REVIEWED_RUNNER_SHA256` with a unit test that the source hashes to it, record `git rev-parse HEAD` and the
runner-path dirty flag in each board receipt, and note in the commands column that the 2026-12-11 evidence was taken
with the scripts at 653e88c. I reviewed the f4f2d16b diff here (see "Runner hardening") and found no blocking issue.

**L6. The independent re-audit of the third session is not bound in the rows.** INT07 relies on the epoch and 16/16
judgements of `k7-v2-board-20261211T011249Z-6a1dfc76`, whose verdicts are computed by the run harness itself. The
bundle-bound re-audit `k7-v2-board-reaudit-20261211T011935Z-ade5b70f` (194d0be) is cited by no row, claim or status
entry. Add it to INT07 (and SDK07) `evidence_ids`.

**L7. Unarchived claims.** ADR 0024:51 and the 175b0dd message say "three mutants of the runner are each caught"; no
receipt or script records them. Either archive the mutant run or drop the sentence.

**L8. Runner lock remains a local DoS point (not a regression).** `/run/lock` is world-writable and sticky. `xilinx`
can open the root-owned 0644 lock read-only and `flock` it (now "board is busy", exit 2), or, after a reboot, pre-create
the file so that root's `O_CREAT` open fails under `fs.protected_regular` ("board lock cannot be opened", exit 2). Both
fail closed. A root-only directory (for example `/run/fv2-board/lock`, 0700) removes it.

**L9. Record-keeping.** The REL05 `reviewer` cell still cites only the 2026-12-10 approvals. In
`owner-approval-20261211-rel05-os03`, `repository_head_at_approval` 334afd9 does not contain the approved bytes
(80bb04b1; 334afd9 has d46f674f): the approved version existed only in the working tree and in the archive copy. Say so
in the receipt note.

## Runner hardening (175b0dd), item 3

- Lock lifetime: `acquire_lock()` returns the descriptor; it is held across the receipt, both boots and every
  `return 1` path, and released in the outer `finally: os.close(lock)`. A leaked descriptor would make
  `test_lock_is_released_after_a_run` fail (flock conflicts across open file descriptions in one process), so the
  test discriminates.
- Error paths and exit codes: busy, link, non-regular file and open failures raise `Rejected` before the `try`, so
  `main()` prints fixed text and returns 2; other `OSError` from `flock` still maps to 2 via `main()`; the
  `BaseException` arm closes the descriptor. Deadline and run failures still return 1 with SoC held (`CTRL=0`) when
  identified. No regression found versus 3c6af13f: same lock path, same ordering (after bundle checks and pynq import,
  before receipt creation and PL access), O_RDWR instead of append is irrelevant to `flock`.
- Host allow-list: `REMOTE_FOLDER` fullmatch replaces a prefix check; `safe()` guards every interpolated name. The
  holder prefix in the controls script is a literal. Fine.
- Not installed on the board: stated in ADR 0024:51 and the commit; not in the ledger (L1).

## Owner approval records, item 4

| Record | Approved vs after-update diff | Matches the receipt note |
| --- | --- | --- |
| owner-approval-20261211-rel05-int07-sdk07 | 2 hunks: approval sentence (line 3), REL05 cell (line 69) | yes; approved bytes = FINAL_REPORT at 83e319e (= `repository_head_at_approval`), after = main |
| owner-approval-20261211-rel05-os03 | 4 hunks: approval sentence, E count line (68/12 to 69/11, REL05 itself), Release row, REL05 cell | yes; after bytes = FINAL_REPORT at 23edaec; approved bytes not in any commit (L9) |
| owner-approval-20261210-rel05-reapproval | 2 hunks: E count line, Release row | yes; approved = cca4bab, after = 27cd654 |
| owner-approval-20261210-rel02-final | 2 hunks: E count line, Release row | yes; at-approval = 27cd654, after = 93d235d |

## Cross-document consistency, item 5

- Counts: 71/9 agrees across release-check, ACCEPTANCE.csv, STATUS.md:3, FINAL_REPORT.md:5 and the module table;
  the history entries in STATUS (69/11, 68/12, 67/13, 66/14) match the approval copies of their day.
- Run ids and commit ids quoted in STATUS, FINAL_REPORT, ACCEPTANCE, HANDOFF and ADR 0024 all exist and resolve;
  runner hashes 3c6af13f (evidence) and f4f2d16b (source at main) are quoted correctly.
- Dates: board clock 2026-09-24 throughout; host UTC 2026-12-11 recorded; ADR hardening section 2026-12-12 matches
  the commit date.
- Inconsistencies: M2 (host-key pin scope), L1 (hardening "pending"), L2 (owner-confirmation caveat), L3
  (FINAL_REPORT untested list, "兩次", REL02 cell), L4 (OS03/CLAIMS reset mid-stream).

## Per-row verdicts

| Row | Verdict |
| --- | --- |
| OS03 | **PASS supportable.** Sources, mutants and receipts match; the OS03 review's limits are carried into the cell. Wording update L4 is an understatement only. |
| INT07 | **PASS supportable.** Every item has evidence; the bitstream and reset-boundary controls are confirmed against the independent board-side copy and against the normal board run. Apply L1 and L6; M1 is a release-check weakness, not an evidence defect for this row. |
| SDK07 | **PASS supportable once the M2 wording is corrected.** Lock, deadline and recovery are physically evidenced; cleanup is agent-verified for the key and owner-confirmed for root items, as the cell says. The "pinned host key" statement must be scoped to the controls run and cleanup. Apply L1. |
| REL05 | **PASS supportable for the current bytes** (b28ea11c, approved 2026-12-11 with only the recorded two-hunk change after). If L2/L3 lead to FINAL_REPORT edits, REL05 needs another re-approval. |

Overall: no high findings; two medium findings (M1, M2) unresolved, so this review's status is FAIL until they are
fixed or the wording is corrected.
