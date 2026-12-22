# ADR 0053: Independent audit of the H2C core sign-off so3

Date: 2026-12-23. Status: accepted. INT05 stays PARTIAL.

## Context

The hardware session reports that the H2C core passed its sign-off (so3, commit `9acd9f3`). INT05 needs PPA numbers that can be recomputed from raw evidence. The core is not the final freeze: the user project wrapper around it is still being signed off, and the official precheck may ask for another SRAM. Its receipts can be read now, so we audit them now. When the freeze comes, the same script runs again with new constants.

## Decision

`tests/audit_h2c_signoff.py` reads the receipts from the hardware repository at one commit, plus a few files from the sign-off folder in WSL. It runs no tool of the chip flow. It replaces the prepared `h2c` profile of `tests/audit_g9_signoff.py` and uses the report readers of that script.

What it recomputes or proves from the raw files:

| Topic | Result |
|---|---|
| Timing at 25 MHz, typical | 6 reports with 1,000 paths each, arithmetic of every path checked: setup +10.663 ns, hold +0.196 ns |
| Nine corners, plain and with a 5 % derate | all met. Smallest setup 0.481 ns (slow), smallest hold 0.0156 ns (fast) |
| Paths that timing ignores | exactly 7: the 3 reset pins and the 4 first synchronizer flops. Found through the flop mapping of the equivalence proof, not through names in the SDC |
| Drivers without wire data | 1,538, and the netlist shows that none of them has a load, so no delay is hidden |
| RTL = synthesized = signed-off netlist | 12,565 of 12,565 comparison points proven in both steps, all 11,334 flops matched, all SRAM pins and output ports present. Both faulty controls were caught. The RTL files are the ones that our H2T target pins |
| Behaviour of the signed-off netlist | 4 hops of a speech stream. Our own reference gives the same 40 logits and 4 classes. The netlist and the RTL give the same words in the same cycles |
| Area | counted in the netlist with the cell sizes of the PDK: standard cells 1,152,453 um2, SRAM 5,121,693 um2, die 2904 x 3507 um |
| Fill and interlayer DRC | hash chain from the layout to the file that the DRC read. The density windows were counted again |
| Power | the groups add up. 50.6 mW active and 48.8 mW idle, which gives 43.1 uJ per hop. This is a tool estimate, not a measurement |
| Supply | static drop 0.457 mV (VPWR) and 0.461 mV (VGND). Highest current is 15.2 % of the PDK limit |

The interlayer DRC failed with 57 markers before it passed, and so3 uses a new version of the DRC deck. The audit therefore checks where the final result comes from. The deck is older than the failing run, the layout was repaired after that run, and the deck differs from the one of G9 so2 only in how it selects local-interconnect shapes. No limit changed.

36 changed receipts (`CONTROLS`) must each be refused by the check they belong to, and for the right reason. The audit runs them every time.

## Evidence

- `k8-h2c-signoff-audit-20261222T175058Z-5f832206`: passed, the final version of the audit.
- `k8-h2c-signoff-audit-20261222T174902Z-7929e897`: passed, the version before.
- `k8-h2c-signoff-audit-20261222T174701Z-db029fec`: failed development run, kept. One control was accepted because it changed an earlier line of the log. Looking at that log led to the check of the DRC deck.

## Findings for the hardware side

1. The DRC report does not name the layout it read. The receipts in Git have neither that hash chain nor the hash of the new deck. We closed the gap from the WSL folder.
2. `meta.json` lists the sign-off scripts as uncommitted and has no hash of them.
3. `ir_drop_worst_v` in `meta.json` is the drop of VPWR. The worse net is VGND.

## Limits

- Record review. No DRC, LVS or timing tool ran again, and the layout itself was not read.
- The SRAM macro has timing data for the typical corner only, so the slow and fast corners do not cover the SRAM. 324 slew markers on SRAM pins remain in the slow corner.
- No gate-level run with delays, no silicon.
- Not the final freeze. INT05 also needs the external core comparison of LAB04.
