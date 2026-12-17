# ADR 0034: O01 accurate scope includes the 16 held-out packages

Accepted 2026-12-17.

## Context

ADR 0030 derived the v1 retirement-timing rules (`packages/fault-sim/v1_cycles.py`) on five frozen packages and labelled
only those `accurate`. The held-out check `tests/o01_holdout.py` then ran the unchanged rules on every other archived
k3-cc-v1 package at the v1 pin: 16 packages, 2 boots each, 1,240,958 retirement edges, 0 mismatches against pinned v1
RTL in XSim (`evidence/o01-holdout-20261213-01`). No package was out of scope.

## Decision

- `VALIDATED` lists those 16 package hashes; `HOLDOUT_RECEIPT_SHA256` pins the receipt. `predict` labels them
  `accurate` with `basis: held-out` (the five derivation packages keep `basis: derived`; anything else stays
  `estimated`).
- `tests/test_o01_cycles.py::ScopeTests` checks that the list is exactly the passing programs of the pinned receipt, that
  it does not overlap the frozen set, and that a package one hex digit away stays `estimated`.
- The rules were not refit. Any change to the timing rules voids both sets until the derivation and the held-out check
  are rerun.

## Consequences

`--cycles accurate` now covers 21 known packages. New programs are still `estimated` until checked on RTL.
