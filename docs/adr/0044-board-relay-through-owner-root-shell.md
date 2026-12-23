# ADR 0044: board session through the owner's root shell

Date: 2026-12-19. Status: accepted (owner instruction in chat: 「現在上板，但你可以用瀏覽器內部的terminal他就是root」).

## Context

ADR 0024 reaches the board with a session SSH key and one NOPASSWD sudo rule for the reviewed runner; the owner types
the xilinx password at install and revoke. For the 2026-12-19 session the owner instead opened the board's Jupyter
terminal (already signed in, running as root) in the agent's built-in browser and told the agent to use it.

## Decision

`tests/board_relay.py` replaces only the transport of `tests/run_v2_board.py` when `FV_BOARD_RELAY` is set:

- The host serves numbered jobs and hash-named file blobs over HTTP on the private board link (192.168.2.1). Each job
  and each answer carries an HMAC-SHA256 over its body with a per-session random key; the board agent stops at the
  first job whose signature or number does not match.
- The agent (`AGENT` in the same file) is fetched by the owner's root shell, checked against its SHA-256 and started
  there with the key. It runs each job with `bash -c` and a timeout.
- Uploaded files are checked on the board with `sha256sum -c` before use.
- Everything else is unchanged: the reviewed runner (`548b17b7…`, ADR 0043) is installed at the same path and checked
  by hash before the first case, it programs only the approved bitstreams, and the receipts and audits are the same.
  Board receipts record `"transport": "owner root shell relay (ADR 0044)"`.

PUT requires one decimal `Content-Length` of at most 64 MiB. The relay returns 411 for a missing length
(including chunked uploads), 400 for invalid or conflicting framing or a truncated body, and 413 above the limit.
It publishes a complete upload by atomic replacement and returns 201. On storage failure it removes its own
staging file and returns 500. The agent prints `rejected job N` and exits 2 before execution for malformed
jobs, including those missing `n`, `cmd` or `timeout`.

## Consequences

- No SSH key and no sudo rule are installed. Revoke = stop the agent, remove the runner, the bitstream copies, the
  install folder and `/var/lib/fv2-board` after archiving it, and stop the host relay.
- The agent runs as root, so for the length of the session anything holding the key can run commands on the board. The
  key lives only in the host scratch folder and the board's process list, and is discarded at revoke.
- The ADR 0024 SSH path stays the default and is still used when `FV_BOARD_RELAY` is unset.

## Addendum 2026-12-22: security review

The agent-run security review (evidence/k5-relay-security-review-20261222) fixed seven findings:

- The key is no longer on the agent command line. The agent reads a 0600 key file once and deletes it, and it is started with the line from `tests/board_relay.py --bootstrap`.
- That start line checks the agent.py hash before running it.
- Job and answer signatures are domain-separated.
- The relay never replaces a delivered inbox file (409).
- The relay has an inbox quota and accepts at most two concurrent upload bodies.
- Dot names and `.part` names are refused.
- `upload()` quotes the shell values it builds.

The key still crosses the cable inside the plain-HTTP Jupyter websocket, so the private-link trust assumption above is unchanged. The new agent first ran on the board on 2026-12-23 (k7-v2-board-20261223T090306Z-7b387817), and its retry was checked there (k8-relay-retry-board-20261223).
