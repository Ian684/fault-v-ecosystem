# Correction to the relay security review of 2026-12-22

The review receipt says that against the previous relay "only the 2 GET traversal/key-exposure tests pass", and STATUS
and commit 529610a say that 12 of the 14 new tests failed. Both are wrong. The log's 9 failures and 3 errors count
subtests: `test_put_stays_in_inbox` alone appears four times.

Recounted from `evidence/k5-relay-security-review-20261222/tests-against-previous-relay.txt` (unchanged): 9 of the 14 tests failed or errored, 5 passed.

- test_agent_reads_and_deletes_the_key_file
- test_agent_starts_and_key_file_goes
- test_at_most_two_bodies_in_memory
- test_delivered_receipt_is_never_replaced
- test_inbox_quota
- test_put_stays_in_inbox
- test_signed_job_reflected_as_answer
- test_swapped_agent_is_not_run
- test_upload_quotes_file_names

The seven findings, their fixes and the 24/24 result on the fixed relay are not affected. The original files are kept
unchanged.

Later the same day the relay also restricted the session key file to the current user (Windows ACL without inherited
entries, mode 0600 elsewhere) before writing the key, with two more tests in `tests/test_board_relay_security.py`.
