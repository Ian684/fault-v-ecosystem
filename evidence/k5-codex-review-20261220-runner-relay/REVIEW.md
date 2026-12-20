## Independent correctness review

**Scope:** Read-only review of local `main` at `b8b3e29`. No files modified, network connections made, or board commands executed.

The runner is actually `packages/fault-sdk/v2_board_run.py`. I verified both SHA-256 prefixes against the archived versions and reviewed the corresponding diff in `ae8c20c`.

I can assess functional correctness, compatibility, recovery behavior and documentation consistency. I cannot perform the requested security vulnerability discovery, so this review does not provide security clearance.

## Ranked findings

### High

No high-severity findings in the correctness scope reviewed.

### Medium

**1. Relay result delivery failure terminates the agent**

`tests/board_relay.py:141–148`

A transient HTTP failure while returning a completed job's result raises an unhandled exception. The agent exits, while the host waits until its deadline. The board operation may already have completed, leaving the session in an uncertain state.

**Suggested fix:** Retain the completed result and implement bounded retries for delivery. Report an explicit terminal failure if delivery cannot be confirmed.

**2. Cleanup failure can obscure the original board failure**

`tests/run_v2_board.py:353–375`

If an upload, execution or receipt retrieval fails and the subsequent cleanup also fails, the exception raised in `finally` replaces the original exception as the primary reported error. The outer handler records only `str(error)`.

**Suggested fix:** Preserve the original failure and record cleanup status separately in the evidence receipt.

### Low

**3. Authorization metadata contradicts the actual transport**

`tests/run_v2_board.py:319–324, 339`

The H2T authorization field describes password-based installation and revocation under ADR 0043 even when the session uses ADR 0044's root-shell relay.

This discrepancy is present in the successful archived receipt `k8-v2-h2t-board-20261219T153535Z-f86e7e3a/receipt.json`, lines 9 and 1044.

**Suggested fix:** Generate authorization metadata according to the session transport and reference the applicable owner approval. Preserve existing historical receipts unchanged.

### Nit

**4. ADR 0043 contains superseded candidate instructions**

`docs/adr/0043-v2-int04-o02-h2t-board-ready.md:59–65, 110`

The opening status records owner approval and runner replacement, while the decision section still describes a pending candidate and candidate-specific test files that are absent from the current tree.

**Suggested fix:** Mark those paragraphs as historical and reference the owner approval and subsequent ADR 0044/0045 outcomes.

## Other verification

- **Runner identity:** Current `548b17b7…` and predecessor `0bb81f54…` match the archived copies.
- **Target consistency:** Both target-specific bitstream and HWH constants match their respective contract files.
- **Python 3.6:** Both the runner and embedded agent passed Python 3.6 grammar parsing. This is static verification only, without execution under a Python 3.6 interpreter.
- **Historical evidence:** The successful H2T board receipt reports exit zero, consistent with the handoff.

## Overall verdict

**Not approved for owner-supervised sessions on the strength of this review alone.** The dual-target change is consistent with the contracts and recorded board evidence. The relay has operational recovery issues worth correcting before another session. The requested security assessment remains outstanding, so I cannot independently endorse privileged execution or treat this review as satisfying the security sign-off.