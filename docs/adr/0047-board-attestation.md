# ADR 0047: owner's board attestation

Date: 2026-12-22. Status: format approved by the owner on 2026-12-22 (「核准格式」, `evidence/owner-approval-20261222-attestation-format`). The owner gave the attestation on 2026-12-23 (`evidence/owner-board-attestation-20261223T092551Z-f51bac37`), which clears the `board` blocker.

## Context

Specification §16.3 says a SHA-256 alone cannot show that a run happened on a real board. The source of a board run must also be checked against a human witness or a device record. `release-check` has always listed `board: PHYSICAL_ATTESTATION_REQUIRED`, but it had no way to read such a record, so the release could never become a candidate. INT06 has an owner witness for the G8 run only.

## Decision

1. `packages/fault-lab/board_attestation.py` defines the format: five yes/no questions, one sentence in the owner's own words, and a device record (hostname, eth0 MAC, SD card CID, kernel) with its raw output or screenshot.
2. The owner approves the format first. The approval is an `OWNER_RECORD` receipt with `approves_format_sha256`. Changing a question or a field changes the hash and needs a new approval.
3. The attestation is a second `OWNER_RECORD` receipt. It lists, with its receipt hash, every physical run behind a PASS or PARTIAL row: runs cited directly, the G8 and G10 hardware runs through the ecosystem's audits of them, and archived runs that a cited re-audit read.
4. `contracts/board_attestation.lock.json` binds both receipts by hash. The file did not exist until the owner answered on 2026-12-23. A new board run behind a row makes it outdated, and the owner is asked again.
5. `release-check` reports `PHYSICAL_ATTESTATION_REQUIRED` without a lock, `PHYSICAL_ATTESTATION_INVALID` when a record is incomplete, changed or unapproved, and `PHYSICAL_ATTESTATION_OUTDATED` when the ledger cites a physical run that the record does not list.
6. `tests/make_board_attestation.py` prepares the form and records the answers. It never supplies an answer or a statement. An agent copies the owner's words literally.

## The list and the early answers (2026-12-22)

The first version of the list held 20 receipts. It missed `k7-v2-board-20261213T132314Z-d81702d1`. That run exited 1 because of a wrong comparison rule for one case, so the ledger cites its re-audit instead, but CC08, OS03 and REL01 still rest on its raw record. `release-check` now follows re-audits to the runs they read and checks those files too. The list has 21 receipts for 19 runs on the board, because two runs were audited twice. A unit test fails when a cited receipt or a claim names a board run that the list lacks.

The form now shows each run's date in Taiwan time, what ran, the consent that the records state, and the rows that use it. Where the records hold no words of the owner, the form says so. The approved questions and fields did not change.

Right after the approval the owner also answered the five questions with yes. Those answers are kept in `evidence/owner-answers-20261222-board-attestation-early`, but they are not the attestation: no device record was attached, the owner had not seen the list, their own sentence was missing, and later board sessions can add runs. The owner is asked again with the final list.

## Limits

- Software cannot prove who answered. The record shows what the owner stated in the named channel.
- The device record identifies the board today. The link to earlier runs rests on the owner's statement, as in INT06.

## Order of the last steps

The attestation covers the runs cited when it is signed, so it comes after the last board session:

1. LAB04 and INT05 pass; the REL01 profile is refreshed at the release commit, with its board run.
2. The owner answers the attestation.
3. REL03 and REL04 pass; `release-check` then returns `RELEASE_CANDIDATE`.
4. `tests/run_local_release_snapshot.py --expect RELEASE_CANDIDATE` builds the final package.
5. The owner approves the final report (REL05). Push and publication need a separate approval.

`tests/rehearse_release.py` (inside WSL, about 35 s) runs steps 2 to 4 on a throwaway clone with assumed PASS rows, the owner's real approval of the format and rehearsal answers.
