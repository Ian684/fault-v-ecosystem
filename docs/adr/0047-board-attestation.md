# ADR 0047: owner's board attestation

Date: 2026-12-22. Status: format proposed; it needs the owner's approval. The `board` blocker stays until then.

## Context

Specification §16.3 says a SHA-256 alone cannot show that a run happened on a real board. The source of a board run must also be checked against a human witness or a device record. `release-check` has always listed `board: PHYSICAL_ATTESTATION_REQUIRED`, but it had no way to read such a record, so the release could never become a candidate. INT06 has an owner witness for the G8 run only.

## Decision

1. `packages/fault-lab/board_attestation.py` defines the format: five yes/no questions, one sentence in the owner's own words, and a device record (hostname, eth0 MAC, SD card CID, kernel) with its raw output or screenshot.
2. The owner approves the format first. The approval is an `OWNER_RECORD` receipt with `approves_format_sha256`. Changing a question or a field changes the hash and needs a new approval.
3. The attestation is a second `OWNER_RECORD` receipt. It lists every physical run cited by a PASS or PARTIAL row with its receipt hash. The G8, G10 and G10b hardware runs appear through the ecosystem receipts that cite them.
4. `contracts/board_attestation.lock.json` binds both receipts by hash. The file does not exist until the owner has answered.
5. `release-check` reports `PHYSICAL_ATTESTATION_REQUIRED` without a lock, `PHYSICAL_ATTESTATION_INVALID` when a record is incomplete, changed or unapproved, and `PHYSICAL_ATTESTATION_OUTDATED` when the ledger cites a physical run that the record does not list.
6. `tests/make_board_attestation.py` prepares the form and records the answers. It never supplies an answer or a statement. An agent copies the owner's words literally.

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

`tests/rehearse_release.py` (inside WSL, about 35 s) runs steps 2 to 4 on a throwaway clone with assumed PASS rows and a rehearsal record.
