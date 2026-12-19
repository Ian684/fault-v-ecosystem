# ADR 0041: second 2.0 target fv2-pynq-h2t-k4_62 staged and locked, not yet active

Date: 2026-12-19. Status: accepted.

## Context

The hardware side approved a second, opt-in 2.0 board target `fv2-pynq-h2t-k4_62` (hardware ADR-0035; manifest commit `0404403`, content sha256 `52f4c761…6276`, hardware commit `80e8693`, bitstream build commit `2dd5595`). It passed a board run on 2026-12-19 at 62.5 MHz (speech 12,000 windows and a 30-minute stress of 1,398,000 windows with 0 mismatches; C08 and the IRQ self-test equal to SIM). The owner decided on 2026-12-19 that the ecosystem adopts it ("都做"). `fv2-pynq-k4_75` stays the default and stays pinned at `f7272017`.

Spec §144 and ADR 0022 put a new hardware contract into staging with a compatibility report and a migration plan; only after the modules pass on it may it become `ACTIVE`.

## Decision

1. The manifest bytes are copied from the hardware Git object to `contracts/staging/` and `contracts/`. `tests/run_v2_h2t_target_staging.py` checks every binding independently: identity and owner approval, the bound decision ADR, commit order (build ≤ hardware ≤ manifest), all 77 bound files, all 41 bitstream sources at both the hardware and the build commit, bit/HWH bytes, the build dictionary, the build's source listing (worktree and Git hashes per file), the four board receipts (the stress receipt through the bound `EXTERNAL.txt`, whose 317,670,785-byte file was hashed here), and that the default k4_75 manifest is unchanged. It also checks what the two targets share: the six common memory-map regions, the halt causes and the identity registers (ID `0xF2B00100`, CAND_ID 4, PARAMS `0x90083128`, so SEQ_CERT=0 on both). The hardware repository's `make_target_manifest_h2t.py verify` runs only as a second check. Receipt: `k7-v2-h2t-target-staging-20261219T135446Z-7f82d2ab`, 24 of 24 checks. The first run, `…135427Z-934c62e7`, failed because the script did not yet read receipts bound through `EXTERNAL.txt`. It is kept.
2. `contracts/target.lock.json` gets a second `v2_targets` entry with status `APPROVED_STAGED`. `fv contract verify` checks both entries. `fv v2 …` serves it only with `--allow-staged-target`; unit tests cover the refusal, a tampered manifest and a missing manifest of the second target.
3. The release preflight now tampers with and removes each locked 2.0 manifest in turn. Both targets fail closed with `V2_CONTRACT_INVALID` (`k9-release-preflight-20261219T135839Z-add6c75d`). Its release-check timeout went from 45 s to 300 s, because the check now verifies about 350 receipts. The first preflight attempt (`…135744Z-43663287`) timed out and wrote no receipt.
4. The compatibility report and migration plan are in `docs/contracts/V2_H2T_COMPATIBILITY.md`.

## Consequences

- The module rows can now be run against a fixed second target identity. None of them is claimed for this target yet.
- Activation needs the module RTL receipts on this target and an owner board session, recorded in a later ADR (same rule as ADR 0025).
- The default target, its lock entry, its activation evidence and every existing receipt are unchanged.
