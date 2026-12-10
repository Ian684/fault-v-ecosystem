# ADR 0022: 2.0 target staged and locked, not yet active

Date: 2026-12-10. Status: accepted.

## Context

The owner approved the 2.0 board target manifest `fv2-pynq-k4_75` in hardware ADR-0029 (manifest commit `2c76601`, content sha256 `a77f2a9a…2855`, hardware commit `f7272017389a`). The owner asked for the manifest to go into staging, be verified there, and then go into the formal lock.

Spec §144 puts a new hardware contract into staging with a compatibility report, a list of affected modules and a migration plan. Only after SDK, CC, Sim, OS, NN, Debug and Lab pass on it may the active target lock change.

## Decision

1. Copy the manifest bytes from the hardware Git commit, not from the working tree, to `contracts/staging/`. `tests/run_v2_target_staging.py` checks every binding independently. The hardware repository's `make_target_manifest.py verify` runs only as a second check. Receipt: `k7-v2-target-staging-20261210T093541Z-25e5b1cb`, 20 of 20 checks.
2. Copy the same bytes to `contracts/fv2-pynq-k4_75.target.json`, and add a `v2_targets` entry to `contracts/target.lock.json` with status `APPROVED_STAGED`. The 1.0 entries are unchanged.
3. `fv contract verify` checks the 2.0 entry: its bytes, its identity and approval, and, when `--hardware` is given, equality with the hardware Git object. `load_profile` and every build, sim and run path still reject it with `UNSUPPORTED_TARGET`.
4. `fv lab release-check` drops the `APPROVED_V2_CONTRACT_REQUIRED` blocker while a locked, approved and unmodified 2.0 manifest is present. A tampered or missing manifest gives `V2_CONTRACT_INVALID`; that case has unit tests and preflight controls.
5. The staging diff and migration plan are in `docs/contracts/V2_COMPATIBILITY.md` (receipt `k7-v2-compatibility-20261210T093827Z-9d6aa1f0`).

The status becomes `ACTIVE` in a later ADR, once the module rows named in the migration plan pass on this target.

## Consequences

- CT08 is supported: authoritative snapshot, staging diff, migration plan, compatibility matrix, and 1.0 targets unchanged.
- The 2.0 module rows (NN06, CC08, INT01, SDK07/SDK08, OS03, DBG05, UI04) now have a fixed target identity to build against. None of them passes yet.
- Board runs follow the manifest's scope: the owner runs them on 192.168.2.99, each run needs the owner's separate approval, and the owner returns the raw receipts.

## Owner confirmation

On 2026-12-10 the REL02 re-check (note N3) said the ADR-0029 commits were made by an AI session in the owner's name. Asked whether the approval was their own decision, the owner replied in the ecosystem session: "Yes, I approved it".
