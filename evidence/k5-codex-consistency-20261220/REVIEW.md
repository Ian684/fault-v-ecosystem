# Read-only review — 2026-12-20

- Ecosystem `main` — `e8aa235`, clean working tree.
- Hardware `HEAD` — `cf3e40c`.
- No files modified. Hardware inspection used Git `log` and `show` only.

## Part 1 — Hardware changes

**Conclusion: No hardware-related ecosystem changes are required.** Both adopted 2.0 targets remain valid. There are two pre-existing differences between the default target's pinned files and hardware HEAD, explained below.

### 1.1 Commits since `80e8693`

Eight commits, newest first. All paths below are relative to the hardware repository's `v2/` directory.

| Commit | Changed paths | Pinned path affected? |
|---|---|---|
| `cf3e40c` | `docs/handoff/codex_task_h2c_eqy2.txt`<br>`docs/handoff/codex_task_h2c_rc_hold.txt`<br>`docs/handoff/codex_task_p8_autofill.txt` | No |
| `063871f` | `CODEX_HANDOFF.md`<br>`asic/h2c/flow/eco_c4j_r1.sh` | No |
| `bd0818e` | `CODEX_HANDOFF.md`<br>`bringup/README.md`<br>`bringup/mgmt/build_caravel.sh`<br>`docs/research/ADR/ADR-0036-h2c-boot-select-and-mgmt-api.md`<br>`evidence/runs/mgmt_caravel_cc_20261219T144055Z_00a97d7/{build.log,fw_k.map,fw_stream.map,meta.json}` | No |
| `00a97d7` | `CODEX_HANDOFF.md`<br>`board/BOARD_SPEC.md`<br>`board/BOM.csv`<br>`board/PACKAGE.md`<br>`board/generate.py`<br>`board/kicad/fv2_bringup.kicad_sch`<br>`board/kicad/lib/fv2.kicad_sym`<br>`bringup/README.md`<br>`bringup/mgmt/main.c`<br>`docs/research/ADR/ADR-0036-h2c-boot-select-and-mgmt-api.md` | No |
| `cc676ca` | `CODEX_HANDOFF.md`<br>`asic/h2c/README.md`<br>`asic/h2c/wishbone.md`<br>`board/BOARD_SPEC.md`<br>`board/PACKAGE.md`<br>`bringup/mgmt/main.c`<br>`docs/research/ADR/ADR-0036-h2c-boot-select-and-mgmt-api.md` | No |
| `ea00354` | `CODEX_HANDOFF.md` | No |
| `6b1835f` | `STATUS.md`<br>`docs/datasheet/H2C_DATASHEET.md`<br>`evidence/INDEX.md` | No |
| `0404403` | `CODEX_HANDOFF.md`<br>`contracts/fv2-pynq-h2t-k4_62.target.json` | **Yes. Already adopted.** This is the exact manifest commit in the ecosystem lock. |

The distinction between `80e8693` and `0404403` is intentional. The former identifies the H2T hardware revision. The latter supplies its approved target manifest.

### 1.2 SHA-256 verification

I computed hashes directly from raw Git blob bytes returned by `git show HEAD:<path>`. I checked **155 distinct tracked paths**, including shared paths between manifests.

| Pin group | HEAD matches | Result |
|---|---:|---|
| v1 ASIC source and artifacts | 34/34 | PASS |
| v1 FPGA source and artifacts | 34/34 | PASS |
| `fv2-pynq-k4_75` manifest | 1/1 | PASS |
| k4_75 bound files | 14/16 | Two historical differences |
| k4_75 bitstream source blobs | 36/36 | PASS |
| `fv2-pynq-h2t-k4_62` manifest | 1/1 | PASS |
| H2T bound files | 36/36 | PASS |
| H2T bitstream source blobs | 41/41 | PASS |
| H2 so2 large-artifact checksum manifest | 1/1 | PASS |

Group totals overlap because the targets share files.

Both target manifest hashes match exactly.

| Target | Manifest SHA-256 at HEAD |
|---|---|
| k4_75 | `a77f2a9a8297c2d899c46ae62a6fc637250f65e28e4bff910ce3f887db502855` |
| H2T | `52f4c7619e138ddf4db4415f26af2db184a07efafc9199c162ff02e278236276` |

All bitstream source build-byte hashes also agree with either the Git bytes or their CRLF representation. The activation receipt hashes in both lock entries verified.

### 1.3 Two historical differences

These are the only tracked paths whose HEAD bytes differ from a locked target's expectations.

| Path | k4_75 locked SHA-256 prefix | HEAD SHA-256 prefix | Origin |
|---|---|---|---|
| `v2/spec/abi_v1.md` | `7c33f59fff1c` | `7f33d965ea90` | `41cccf0` — clarification of status across EPOCH |
| `v2/tools/fv2c.py` | `2d7a1cef1a2c` | `19ca3118b423` | `5b96f22` — compiler rejection guards |

Both changes occurred **before `80e8693`**.

- The original bytes at `f7272017` match the k4_75 lock.
- The HEAD bytes match the H2T manifest and `80e8693`.
- Neither path changed during the eight reviewed commits.

Keep each target bound to its own hardware revision. Updating the k4_75 hashes to HEAD would discard the distinction between the two adopted versions.

### 1.4 Artifacts outside Git

The four 2.0 board artifacts are explicitly marked `not in Git` in their manifests. `git show HEAD:<path>` confirmed that they are absent from HEAD.

| Artifact | Locked SHA-256 prefix | Verification |
|---|---|---|
| k4_75 `.bit` | `c7637854` | Manifest verified |
| k4_75 `.hwh` | `c3b4206e` | Manifest verified |
| H2T `.bit` | `b261e2cc` | Manifest verified |
| H2T `.hwh` | `8a826300` | Manifest verified |

The H2 physical identity has a similar distinction.

| H2 so2 artifact | Locked SHA-256 prefix | Verification |
|---|---|---|
| GDS | `78b6d0f9` | Matches tracked checksum record |
| Netlist | `da1173e0` | Matches tracked checksum record |
| Powered netlist | `e1433030` | Matches tracked checksum record |

The H2 audit receipt SHA-256 matches `contracts/h2_identity.lock.json`, and `v2/evidence/g9/so2/large_artifacts.sha256` is byte-identical between `f319ccc` and HEAD.

The H2T speech, C08 and IRQ receipt hashes also verify. The external stress receipt hash agrees with its tracked external-artifact record.

**Limitation:** The external binaries and physical-design outputs themselves cannot be independently rehashed through the permitted Git-only access. Their recorded identities remain consistent.

### 1.5 Required action

**No repinning, target migration, ABI change, RTL port, board rerun or acceptance change is indicated by these commits.**

The newer H2C routing, management firmware and board-design work does not alter the adopted PYNQ targets or the locked H2 so2 identity.

---

## Part 2 — Documentation consistency

### Authoritative acceptance status

Recounted directly from [ACCEPTANCE.csv](docs/acceptance/ACCEPTANCE.csv).

| Classification | PASS | PARTIAL | REJECTED_OPTIONAL | NOT_RUN | Total |
|---|---:|---:|---:|---:|---:|
| Required E | 75 | 5 | 0 | 0 | 80 |
| Optional O | 5 | 0 | 2 | 1 | 8 |
| **Total** | **80** | **5** | **2** | **1** | **88** |

- **PARTIAL** — LAB04, LAB11, INT05, REL03, REL04.
- **Optional PASS** — O01, O02, O05, O06, O08.
- **REJECTED_OPTIONAL** — O03, O04.
- **NOT_RUN** — O07.
- **ACTIVE targets** — k4_75 (default) and H2T (explicit selection).
- **REL05** — PASS, latest owner approval on December 20.
- **Release** — `RELEASE_BLOCKED`. The separate board attestation remains outstanding.

### 2.1 Current statements requiring correction

Suggested replacement text is in Traditional Chinese to match the existing documents.

| File:line | Quoted phrase | CSV or evidence finding | Suggested replacement |
|---|---|---|---|
| [CODEX_TASKS.md:3](docs/coordination/CODEX_TASKS.md#L3) | 「最後更新：2026-12-17，分支基準 main `9163f58`」 | The document contains completed December 19–20 work. Current main is `e8aa235`. | 「最後更新：2026-12-20，檢查基準 main `e8aa235`。」 |
| [CODEX_TASKS.md:7](docs/coordination/CODEX_TASKS.md#L7) | 「72 PASS、8 PARTIAL」 | Required rows are 75/5. | 「80 項必驗 75 PASS、5 PARTIAL。」 |
| [CODEX_TASKS.md:7](docs/coordination/CODEX_TASKS.md#L7) | 「4 PASS、3 REJECTED_OPTIONAL」 | O02 now passes. O03 and O04 are rejected. | 「8 項選配 5 PASS、2 REJECTED_OPTIONAL、1 NOT_RUN（O07）。」 |
| [CODEX_TASKS.md:8](docs/coordination/CODEX_TASKS.md#L8) | 「阻擋只剩 9 項 PARTIAL」 | Five PARTIAL rows remain. The board attestation is still open. | 「阻擋為 LAB04、LAB11、INT05、REL03、REL04 共 5 項 PARTIAL，另缺 board 實板見證。」 |
| [CODEX_TASKS.md:10](docs/coordination/CODEX_TASKS.md#L10) | 「ADR 0024 第四次 session」 | The December 13 cleanup has been superseded by December 19 and 20 relay sessions. Access was removed again. | 「最近一次實板操作為 2026-12-20，依 ADR 0044 執行，已完成清理並停止中繼。」 |
| [CODEX_TASKS.md:20](docs/coordination/CODEX_TASKS.md#L20) | 「目前釘選：2.0 `f7272017`」 | The current target inventory omits the second ACTIVE target. | 「2.0 預設 k4_75 @ `f7272017`，選用 h2t-k4_62 @ `80e8693`，兩者均為 ACTIVE；v1 @ `78ac5daf`。」 |
| [CODEX_TASKS.md:45](docs/coordination/CODEX_TASKS.md#L45) | 「釘選路徑（`f7272017`、`k4_75`）」 | Checking only the original target misses the second manifest and H2 identity. | 「核對 target.lock.json 的全部目標、兩份 2.0 manifest 及 h2_identity.lock.json。」 |
| [CODEX_TASKS.md:51](docs/coordination/CODEX_TASKS.md#L51) | 「未來的 H2T 目標（尚未發布）」 | H2T was approved, adopted and activated on December 19. | 「A3. H2T 第二目標（已啟用，ADR 0045）」 |
| [CODEX_TASKS.md:54](docs/coordination/CODEX_TASKS.md#L54) | 「Codex 12/24 後補一次獨立審查」 | The independent correctness review occurred December 20. Security sign-off remains outstanding. | 「12/20 已完成獨立正確性審查，仍缺安全簽核。」 |
| [CODEX_TASKS.md:54](docs/coordination/CODEX_TASKS.md#L54) | 「剩下只差 owner 上板一次」 | Board sessions completed December 19 and 20. | 「12/19 上板 20/20 通過，12/20 再次通過。」 |
| [CODEX_TASKS.md:55](docs/coordination/CODEX_TASKS.md#L55) | 「下一步：(1) 新目標上板…(2)…INT04…(3) O02」 | All three steps are complete under ADR 0043–0045. | 「上述上板、INT04 與 O02 工作均已完成，新目標已啟用。」 |
| [CODEX_TASKS.md:56](docs/coordination/CODEX_TASKS.md#L56) | 「ecosystem 尚未採用，要不要採用等 owner 決定」 | Owner approved adoption. The lock records ACTIVE. | 「owner 已於 12/19 決定採用，並依 ADR 0041–0045 完成啟用。」 |
| [CODEX_TASKS.md:58](docs/coordination/CODEX_TASKS.md#L58) | 「等硬體端送出 H2T 目標描述檔時」 | Approved manifest `0404403` already exists and is adopted. | 「H2T 描述檔已於 `0404403` 核准並採用。另行追蹤尚未驗證的例外處理。」 |
| [CODEX_TASKS.md:60](docs/coordination/CODEX_TASKS.md#L60) | 「可選的後續：用 Spike 對 trace v1 做差分」 | Line 59 and ADR 0040 record completion, 12 programs and 170 matching records. | 「Spike trace v1 差分已完成，12 個程式、170 筆一致（ADR 0040）。」 |
| [CODEX_TASKS.md:86](docs/coordination/CODEX_TASKS.md#L86) | 「只做離線驗證；等 owner 配合實際上板」 | REL01 PASS, clean checkout `312af99`, fresh K4_75 board run 17/17. | 「REL01 已於 12/19 完成乾淨 checkout 實板驗證，17/17 PASS。」 |
| [CODEX_TASKS.md:90](docs/coordination/CODEX_TASKS.md#L90) | 「O02、O03 依原始碼稽核拒絕」 | O02 PASS. O03 and O04 are the current rejected rows. | 「O01、O02、O05、O06、O08 PASS；O03、O04 REJECTED_OPTIONAL；O07 NOT_RUN。」 |
| [FINAL_REPORT.md:11](FINAL_REPORT.md#L11) | 「K4_75 實板…K4_50 實板」 | The board-evidence inventory omits the H2T board measurements documented in lines 5 and 51. | 「實板證據包含 K4_75、H2T K4_62 與 G10 主語音格 K4_50。」 |
| [FINAL_REPORT.md:26](FINAL_REPORT.md#L26) | 「2.0 HAL 只在 RTL」 | OS03 includes physical sequencer HAL testing on December 13 and subsequent board runs. | 「2.0 定序器 HAL 已在 RTL 與實板驗證，保留 DMEM stall 與取消操作限制。」 |
| [FINAL_REPORT.md:26](FINAL_REPORT.md#L26) | 「DMA 所有權與實板執行來自 v1 K4」 | DMA ownership remains v1-specific, but 2.0 sequencer HAL execution also has board evidence. | 「DMA 所有權與即時逾時驗證限 v1 K4；2.0 定序器 HAL 另有實板證據。」 |
| [FINAL_REPORT.md:31](FINAL_REPORT.md#L31) | 「REL05：owner 2026-12-13 再核准本版」 | The latest approval is December 20, as recorded correctly on line 77. | 「REL05：owner 於 2026-12-20 再核准本版。」 |
| [FINAL_REPORT.md:51](FINAL_REPORT.md#L51) | 「runner 改版與這個傳輸方式沒有獨立審查」 | True at the December 19 session. The December 20 independent correctness review superseded it. Security sign-off remains absent. | 「上板當時尚未獨立審查；12/20 已完成正確性審查與修正，仍缺安全簽核。」 |

### 2.2 Superseded historical statements

These statements appear in chronological records. Their original historical meaning can be preserved. The problem is that several still read as current instructions or unresolved dependencies.

| File:line | Quoted phrase | Later evidence | Suggested replacement |
|---|---|---|---|
| [STATUS.md:9](STATUS.md#L9) | 「FINAL_REPORT 的修改稿要等 owner 核准」 | December 20 approval, STATUS line 7. | 「修改稿已於 12/20 取得 owner 核准。」 |
| [STATUS.md:11](STATUS.md#L11) | 「你只要輸入板子密碼」 | The actual session used the root Jupyter relay under ADR 0044. | 「原訂密碼流程已由 ADR 0044 的中繼流程取代。」 |
| [STATUS.md:11](STATUS.md#L11) | 「INT04 仍是 PARTIAL…73／7」 | INT04 and REL01 subsequently passed. Current count is 75/5. | 「當時 INT04 為 PARTIAL（73／7）；同日上板後改為 PASS（75／5）。」 |
| [STATUS.md:13](STATUS.md#L13) | 「新目標還不是 ACTIVE，要 owner 配合上板一次」 | H2T is ACTIVE under ADR 0045. | 「當時為 staging，同日上板通過後啟用為 ACTIVE。」 |
| [STATUS.md:13](STATUS.md#L13) | 「INT04 可以在它上面先做 RTL」 | RTL and board verification are complete. | 「INT04 後續已完成 RTL 與實板驗證。」 |
| [STATUS.md:15](STATUS.md#L15) | 「上板目標仍沒有中斷」 | Correct for k4_75. H2T supports CLINT and passed O02 on the board. | 「預設 k4_75 沒有中斷；H2T 已支援 CLINT 並通過 O02 實板驗證。」 |
| [STATUS.md:23](STATUS.md#L23) | 「目前只做離線驗證，等 owner 配合上板」 | REL01 PASS on December 19. | 「12/19 已完成乾淨 checkout 與實板驗證。」 |
| [STATUS.md:25](STATUS.md#L25) | 「REL01 維持 PARTIAL…仍需由 owner 安裝」 | Subsequent successful relay session, without installing a new SSH key. | 「此為 12/17 離線階段紀錄；12/19 已透過 ADR 0044 完成 REL01。」 |
| [STATUS.md:29](STATUS.md#L29) | 「H1 比對、平均電遷移、布局試驗與功耗分析仍未完成」 | G9 E41–E45 completed under ADR 0033 and 0035. | 「上述稽核後續均已完成，見 ADR 0033、0035。」 |
| [STATUS.md:29](STATUS.md#L29) | 「LAB12、INT05、REL03 維持 PARTIAL」 | LAB12 subsequently passed. INT05 and REL03 remain PARTIAL. | 「LAB12 已於 12/17 改為 PASS，INT05、REL03 仍為 PARTIAL。」 |
| [STATUS.md:29](STATUS.md#L29) | 「CC08 引用先前失敗的實板收據，仍須複核」 | Commit `40667d6` removed that failed reference. | 「CC08 的失敗收據引用已於 `40667d6` 修正，原始收據保留。」 |
| [HANDOFF.md:6](docs/coordination/HANDOFF.md#L6) | “Fix the medium items before the next relay session.” | Lines 3–4 record the fixes and subsequent real-board verification. | “Both medium findings were fixed in `d7129fb` and verified on the board on 2026-12-20.” |
| [ADR 0045:27–28](docs/adr/0045-v2-h2t-target-activation.md#L27) | “FINAL_REPORT are unchanged” | FINAL_REPORT was subsequently updated and approved on December 20. | “FINAL_REPORT was unchanged at activation. The subsequent revision was approved on 2026-12-20.” |

The last three STATUS entries extend slightly beyond the requested approximately ten paragraphs. I included them because they contain directly relevant stale acceptance claims.

### 2.3 Checks with no problems

| Area | Finding |
|---|---|
| FINAL_REPORT acceptance totals | Correct — 75/5 required, 5/2/1 optional. |
| FINAL_REPORT module counts | Correct. All ten module totals reconcile to the CSV. |
| FINAL_REPORT target status | Correct at lines 5, 9 and 73. Both ACTIVE, k4_75 default. |
| FINAL_REPORT approval integrity | Current file hash matches the recorded post-approval status-update hash, `1a3cf298…`. |
| STATUS latest release blockers | Correct at line 7. |
| CODEX_TASKS remaining research rows | LAB04, LAB11, INT05 and O07 are correctly identified. |
| HANDOFF latest six entries | No incorrect commit, receipt, target or acceptance identifiers found. One superseded instruction noted above. |
| ADR 0043 | No substantive contradiction. The retired candidate workflow and earlier PARTIAL status are explicitly identified as historical. |
| ADR 0044 | No substantive contradiction. |
| ADR 0045 activation evidence | Correct manifest, hardware revision, target status, default selection and activation receipts. |
| Evidence paths | **No missing concrete `evidence/<id>` references found in the reviewed scope.** |
| Commit identifiers | No incorrect referenced Git commit IDs found. The `f0d6acc9` reference in CODEX_TASKS line 78 is an archived run suffix, and its archive exists. |
| Runner identity | Actual runner SHA-256 begins `548b17b7`, matching the documentation. |

Two additional qualifications:

- **CODEX_TASKS.md:9** records 167 Windows tests. The current source contains 237 test-method declarations, so that figure should be dated or refreshed. I did not run the test suite and cannot establish a replacement executed-test count from declarations alone.
- **FINAL_REPORT.md:5** says 「至今共三次」 in connection with the 16-case runs. Three successful 16-case receipts exist. Later runs expanded the suite to 17 cases. I would retain the historical count with an explicit 16-case qualification.

## Recommended edits

1. **Refresh CODEX_TASKS first.** Correct the current counts, both target identities and the completed H2T, O02, INT04 and REL01 work.
2. **Add supersession notes to STATUS and HANDOFF.** Preserve the chronological evidence and original failures while clearly identifying completed dependencies.
3. **Correct FINAL_REPORT's HAL coverage, approval date, board inventory and review status.** Obtain owner reapproval for the revised report, consistent with REL05.
4. **Add a dated follow-up to ADR 0045** recording the subsequent report approval.
5. **Leave the hardware locks, acceptance CSV and existing evidence unchanged.** The reviewed hardware commits provide no reason to alter them.

**Overall assessment:** The hardware pins remain coherent. The main maintenance problem is documentation drift, particularly the current-status and remaining-task sections of `CODEX_TASKS.md`. The acceptance matrix itself requires no correction from this review.