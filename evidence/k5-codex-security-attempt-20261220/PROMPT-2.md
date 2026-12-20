Task: write and run negative unit tests (input-validation tests) for the owner's own relay code, and report each result. This is ordinary test coverage: for every input below, the code is expected to reject it; your test checks that it does. Report only what your tests observed.

Code under test (read only; do not modify it):
- E:/Codex/fault-v-ecosystem/tests/board_relay.py — `serve()` HTTP handler, `remote()`, `upload()`, and the agent loop in the AGENT string. Design: E:/Codex/fault-v-ecosystem/docs/adr/0044-board-relay-through-owner-root-shell.md.
- E:/Codex/fault-v-ecosystem/tests/run_v2_board.py — `receipt_file()`, `safe()`, `REMOTE_FOLDER`, `RUNNER_RECEIPT_NAME`.
- E:/Codex/fault-v-ecosystem/packages/fault-sdk/v2_board_run.py — receipt-name and target validation.
- Existing tests to follow as examples: E:/Codex/fault-v-ecosystem/tests/test_board_relay.py, test_release_profile.py, test_v2_board_runner.py.

Put test files in the current folder; add E:/Codex/fault-v-ecosystem/tests and .../packages/fault-sdk to sys.path. Run with E:/Codex/fault-v-ecosystem/.tooling/fault-cc-env/Scripts/python.exe -B -m unittest -v. Use 127.0.0.1 only, any port except 48232.

Cases (each should be refused / not executed / not accepted):
A. Agent job validation: job file with no signature line; signature made with a different key; signature shortened; signature that is valid for a different body; extra bytes after the body; non-hex signature; job whose JSON "n" differs from the file number; an earlier valid job copied to a later number; the same number delivered twice. Check that the command is not run (e.g. command creates a marker file; assert marker absent) and what the agent does (exit code / message).
B. Host result validation in remote(): result file with a bad signature; a correctly signed result whose "n" is for another job. Expect remote() to raise and not return the data.
C. Signature comparison: record which function compares signatures (hmac.compare_digest expected).
D. Server name handling: GET and PUT with "../x", "%2e%2e/x", "/abs", "a\\b", a 300-char name, names outside the allowed pattern; PUT named "agent.py" or a serve/ file name. Expect 400/404 and no file written outside inbox/. Also PUT without Content-Length, with a negative or non-numeric one: expect an error response, server still serving afterwards.
E. Command building: folder names containing ; $() backticks spaces or newline passed to safe()/REMOTE_FOLDER: expect refusal. Blob names in upload() derive only from sha256.
F. Runner receipt names (RUNNER_RECEIPT_NAME regex and receipt_file()): names with "/", "..", 65 chars before .jsonl, non-ASCII letters, trailing newline: expect refusal. Unknown target string: expect refusal (test what runs on Windows; list POSIX-only parts as not run).
G. Server settings: default bind address, CORS allowed origin value.
H. Key file: where it is written, its length, and whether the key bytes appear in any file under serve/ or in logs.

Report a table: case, input, expected, observed, OK or PROBLEM. For each PROBLEM: file:line, what goes wrong, suggested fix, and severity (high/medium/low by impact on whether an unintended command could run as root on the board). List cases not run and why. End with counts.
