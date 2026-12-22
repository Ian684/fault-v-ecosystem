# Security review of the board relay (ADR 0044) and the G10b board script, 2026-12-22

Reviewer: Claude Opus 5.5 (agent). This is not an independent human review. Owner request (2026-12-22): do the
security review with our own tests.

Scope:
- `tests/board_relay.py`: the host HTTP relay, the signed job and answer protocol, `upload()`, and the board agent
  (`AGENT`).
- Key handling during a session.
- The board script of the last session, hardware `v2/benchmarks/g10b/board/fv2_host_g10b.py` @ 4bf3529. Read only.

Threat model: the board and the PC share a private cable (192.168.2.0/24). The owner's Jupyter on the board is plain
HTTP. The agent runs as root. The attackers considered are:
- (a) any other process or user on the board;
- (b) any HTTP client that can reach the relay port;
- (c) a mistake in host-side file names.

An attacker who can read or alter traffic on the cable already controls the Jupyter root terminal. That case is out
of scope, and the residual risks below say so.

Relay sha256: before `9d2a101b…` (HEAD 4da0722), after `b933afea…`. Agent sha256 after: `d538b657…`.

## Findings and fixes

| # | Finding | Severity | Fix | Test |
|---|---|---|---|---|
| 1 | The key was on the agent's command line, so any board user could read it from `/proc/<pid>/cmdline` and `ps` for the whole session. It also stayed in the Jupyter terminal scrollback ("Done nohup python3 agent.py … <key>") and in the shell history. With the key, a board user can PUT a forged signed answer and fake any receipt. | High | The agent takes `RELAY KEY_FILE [FIRST]`, reads the 0600 key file once and deletes it. `bootstrap_command()` / `--bootstrap` prints the start line. The line starts with a space so bash keeps it out of the history. | `KeyHandling.test_agent_reads_and_deletes_the_key_file`, `Bootstrap.test_agent_starts_and_key_file_goes` |
| 2 | The agent and the file lists were fetched over plain HTTP with no check. In the 2026-12-21 session, TARS.SHA256 came over the same unchecked channel as the tars. Anyone able to answer on the relay port could have served a different `agent.py`, which runs as root. | High | The start line embeds the sha256 of `agent.py` computed on the host and runs `sha256sum -c` before starting it. Files sent through `upload()` were already checked against hashes inside the signed job. Ad-hoc bundles should use the same pattern: hashes in the signed job, not a served list. | `Bootstrap.test_swapped_agent_is_not_run` |
| 3 | The same key signed jobs and answers with no domain separation. Today the JSON shapes keep them apart, but only by accident. | Medium | Signatures cover `fv-relay-job\n` or `fv-relay-answer\n` plus the body. | `Signatures.test_signed_job_reflected_as_answer`, `test_agent_refuses_an_answer_signature_on_a_job` |
| 4 | A PUT replaced an existing inbox file. Any client on the port could overwrite a delivered receipt (for example `B10-receipts.jsonl`) after the real upload. | Medium | The relay answers 409 when the name exists, and stores with `os.link`, which never overwrites. | `FileAccess.test_delivered_receipt_is_never_replaced` |
| 5 | No limit on the total inbox size or on concurrent bodies. Each PUT reads up to 64 MiB into memory in its own thread, so a client could fill the host's memory or disk. | Medium | Inbox quota of 1 GiB (413). At most 2 bodies at a time (503). | `Resources.test_inbox_quota`, `test_at_most_two_bodies_in_memory` |
| 6 | The name rule allowed `..`, `.hidden` and `*.part` names. GET was still confined to `serve/`, and no traversal worked, but `..` and `.part` collide with the staging logic. | Low | Names may not start with a dot, and PUT refuses `.part`. | `FileAccess.test_put_stays_in_inbox` |
| 7 | `upload()` put host file and folder names into the board shell command unquoted. A local name such as `a; rm …` would have run on the board as root. | Low (host names are ours) | `shlex.quote` on every interpolated value. | `KeyHandling.test_upload_quotes_file_names` |

Checked and fine before the change:
- GET never leaves `serve/`. 17 traversal forms were tried: encoded, backslash, drive letter, NUL, `serve/../key`, and others. None returned the key or a file outside `serve/`.
- Nothing served contains the key.
- Jobs carry their number, and answers must match it (replay of an answer for another job is rejected).
- The agent rejects malformed jobs, NaN and wrong types before running anything (existing `test_board_relay.py`).

## Evidence that the tests detect the old behaviour

The same 14 security tests were run against the previous relay (HEAD 4da0722), with only the two new constants added
so the module imports (`tests-against-previous-relay.txt`). The result was 9 failures and 3 errors, covering every
finding above. The traversal tests passed in both versions. Against the fixed relay, all 24 relay tests pass
(`tests-fixed.txt`: the 14 new tests plus the 10 existing ones, updated for the key file, the signature prefix and 409).

## G10b board script (hardware 4bf3529), read only

- `/dev/mem` is mapped only for the PL window `BASE 0x43C00000`, `SPAN 0x10000`.
- File names are a fixed tuple. Every payload hash is checked against `job.json` and `SHA256SUMS` before the
  overlay loads.
- The receipt is opened with `"x"`, so it is never overwritten.
- No shell, `eval` or network.

No finding. Integrity of `job.json` itself depends on the transport, which is finding 2.

## Residual risks, not fixed

- The key still crosses the cable in clear text, inside the Jupyter websocket, when the start line is typed. Anyone
  who can read the cable can also drive the root terminal directly, so the relay cannot do better than Jupyter on
  plain HTTP. A fix would need HTTPS on the board's Jupyter.
- Job contents and answers are signed but not encrypted. They are visible on the cable; they contain no secrets.
- A client on the port can still deny service, for example by uploading a forged `out-N.json` first. `remote()`
  then fails closed with "bad signature" and the run stops. Nothing forged is accepted.
- The history exclusion relies on `HISTCONTROL` containing `ignorespace`, the Ubuntu default. Not checked on the
  board image.
- None of this has run on the board yet. The next board session will be the first to use the new agent and start
  line.
