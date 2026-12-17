# ADR 0032: Core H2 identity is the Fault-V 2.0 H2 so2 sign-off

Accepted 2026-12-17 (owner decision).

## Context

release-check always listed `h2: CORE_H2_IDENTITY_REQUIRED` as a fixed external input. The specification asks for the
core's H2 identity but the ecosystem had no rule for which physical design that is. The hardware session reported the
G9 H2 sign-off (hardware `f319ccc`, implementation `p860x590k5r`, sky130A, 25 MHz TT 3-RC STA, DRC/antenna/LVS clean),
and the ecosystem recomputed it independently (ADR 0031, `k8-g9-signoff-audit-20261216T235315Z-82294870`; Claude rerun
`k8-g9-signoff-audit-20261217T000753Z-06c23dda`, mutants 5/5 rejected).

Asked whether the specification's core H2 identity is this 2.0 H2 sign-off, the owner answered: 是.

## Decision

- `contracts/h2_identity.lock.json` pins the identity: hardware commit `f319ccc`, the audit run and its receipt hash, and
  the GDS, netlist and power netlist SHA-256 (78b6d0f9…, da1173e0…, e1433030…).
- `release_check.h2_identity_issue` clears the `h2` blocker only when the lock exists, this ADR exists, the pinned audit
  receipt has the locked hash, exited 0, names the locked commit, and its recomputed artifact hashes contain each locked
  artifact hash. Any mismatch keeps the release blocked with a specific code (`CORE_H2_AUDIT_HASH_MISMATCH`,
  `CORE_H2_ARTIFACT_MISMATCH`, …).

## Consequences

- The identity is ROUTED evidence, not silicon. Clearing the `h2` input does not pass LAB12, INT05 or REL03: E41, E43
  average EM, E44 and E45 remain open on the G9 gate and keep those rows PARTIAL.
- A later re-sign-off (new GDS or netlist) needs a new audit, a new lock and an owner decision; the old lock is replaced
  only by a new commit, and the old receipts stay.
