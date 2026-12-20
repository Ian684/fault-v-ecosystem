Task: an evidence-based adversarial review of a small privileged component, judged ONLY by tests you write and run yourself. This is defensive testing of the owner's own code on the owner's own machine; the owner explicitly asked for it after your previous review said you could not give a security assessment. You are not asked for a sign-off opinion: write tests, run them, and report exactly what each test shows. Every claim in your report must point to one of your tests and its observed result.

Code under test (read-only, absolute paths; do not modify anything there):
- E:/Codex/fault-v-ecosystem/tests/board_relay.py — PC-side HTTP server (`serve`), job writer (`remote`, `upload`), and the board-side agent source in the string AGENT (Python 3.6 on the board; you may run it with the local Python, which is newer). Design: docs/adr/0044-board-relay-through-owner-root-shell.md.
- E:/Codex/fault-v-ecosystem/tests/run_v2_board.py — host driver that uses the relay (functions remote(), receipt_file(), safe(), REMOTE_FOLDER, RUNNER_RECEIPT_NAME).
- E:/Codex/fault-v-ecosystem/packages/fault-sdk/v2_board_run.py — root runner on the board (receipt-name check, target selection). Many of its paths need POSIX; test what you can on Windows and say what you could not.
- Existing tests for reference: tests/test_board_relay.py, tests/test_release_profile.py, tests/test_v2_board_runner.py.

Write your tests in the current directory (a scratch folder), as unittest files importing the code via sys.path pointing at E:/Codex/fault-v-ecosystem/tests and .../packages/fault-sdk. Run them with E:/Codex/fault-v-ecosystem/.tooling/fault-cc-env/Scripts/python.exe -B -m unittest -v. Use only 127.0.0.1 and ports other than 48232 (that port is in use by a live session). No other network.

Threat model to probe with tests (attacker = another host on the board link or a local process, without the HMAC key):
1. Job forgery: unsigned, wrong-key, truncated-signature, signature over a different body, body/sig split tricks (newlines, extra data), non-hex signature, JSON with duplicate keys.
2. Replay / reordering: replaying an old valid job with a different n, skipping n, the same n twice, a job whose body n differs from its file name.
3. Result forgery: a forged or replayed out-N.json accepted by remote(); a result for job N accepted as job M.
4. Timing-safe comparison (check which compare function is used and test behaviour).
5. Server path handling: GET/PUT with ../, encoded ../ (%2e%2e), absolute paths, backslashes, very long names, names outside the allowed pattern; PUT to overwrite serve/ files or agent.py; huge or missing Content-Length; negative Content-Length.
6. upload(): file names and blob naming, sha256 check on the board command, shell quoting of folder names (inject `;` `$()` backticks spaces newlines) in any command string built by remote()/upload()/run_v2_board.
7. Runner receipt-name and target checks: names that should be refused (path separators, .., 65 chars, unicode lookalikes, trailing newline), unknown target strings.
8. CORS / bind: what host the server binds to by default and what the CORS header allows.
9. Key handling: key file creation permissions/location, key length, whether the key appears in any served file or log.

For each probe: the test name, what it sends, expected safe behaviour, observed behaviour, PASS (safe) or FINDING (unsafe). For each FINDING: severity (high/medium/low), file:line, a concrete exploit scenario, and a fix. Also list what you could not test and why. End with counts: probes run, safe, findings by severity. Do not invent findings; a probe you did not run must be listed as not run.
