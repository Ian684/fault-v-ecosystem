You are an independent security and correctness reviewer for the repository in the current directory (fault-v-ecosystem, local git, branch main). Read-only: do not modify any file, do not run anything that touches the network or a board.

Review two board-side components that were changed on 2026-12-19 without independent review:

1. The board runner `tests/v2_board_run.py` (now SHA-256 548b17b7...). Compare it with its previous reviewed version: `git diff ae8c20c~1 ae8c20c -- tests/v2_board_run.py` (old hash 0bb81f54...). It runs as root on a PYNQ board (Python 3.6). The change makes it accept a second locked target `fv2-pynq-h2t-k4_62` in addition to `fv2-pynq-k4_75`. Context: docs/adr/0043-*.md, contracts/target.lock.json, tests/test_v2_board_runner.py.
2. The relay `tests/board_relay.py` (ADR docs/adr/0044-board-relay-through-owner-root-shell.md) and how `tests/run_v2_board.py` uses it. A PC-side HTTP server serves HMAC-signed jobs; a board-side Python 3.6 agent (the AGENT string) running as root polls, verifies HMAC, runs `bash -c`, and PUTs signed results. Tests: tests/test_board_relay.py.

Look for: ways a job could run without a valid HMAC or out of order / replayed; timing-unsafe comparison; path traversal in served or PUT paths (blob names, inbox names); CORS or bind-address exposure beyond the board link; receipt-name validation in the runner (regex [A-Za-z0-9_-]{1,64}\.jsonl) and anything that lets a caller pick an unlocked bitstream or target; Python 3.6 compatibility; error paths that would leave the board in a bad state; mismatches between ADR text and code.

Output: a ranked list of findings. For each: severity (high/medium/low/nit), file:line, the concrete failure scenario, and a suggested fix. Then a one-paragraph overall verdict ("acceptable for owner-supervised sessions" or not, and why). Say plainly if you found nothing of a given severity. Do not invent findings.
