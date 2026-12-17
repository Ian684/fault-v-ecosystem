# ADR 0033: Independent audit of G9 E41 (identities) and E43 (average EM)

Accepted 2026-12-17.

## Context

On 2026-12-17 the hardware session marked E43 PASS (average-EM screen on so2, hardware e2849a9) and, after the owner
decided that "same capacity" means memory capacity, E41 PASS (identity record, 4b1d499 and 193bdbb). ADR 0031 audited
the so2 sign-off but listed E41 and E43 average EM as open.

## Decision

`tests/audit_g9_gate.py` (hardware read at f5dcd0b through git; WSL files read only) recomputes both:

- **E43:** `tests/g9_gate_wsl.py` reads the psm reports (188,251 VPWR and 187,955 VGND resistors), the EM limits from the
  PDK tech LEF named by the run's resolved config (`sky130_fd_sc_hd__nom.tlef`, Ciel 8afc8346), and the narrowest
  power-strap width per layer from the final DEF. It does not use the hardware's `pdn_geometry.txt` or checker.
  Result: worst 20.0% of the limit (VPWR met1->met2 via, single-cut assumption), equal to the hardware screen per category.
- **E41:** H1 (W26 delivery) and H2 (so2) have the same tool image, Ciel revision, tt library, the three SRAM macro views,
  and 18 SRAM instances each (counted in both netlists); H2's netlist is the one in `contracts/h2_identity.lock.json`.
- Controls rejected: an injected 0.30 mA via current, a changed report hash, a changed macro hash, a changed SRAM count
  and a changed strap width. Run `k8-g9-gate-audit-20261217T020054Z-7cf09b6c`.

## Consequences and limits

- Power and so EM currents come from OpenSTA default activity, the same as the IR analysis; E45's workload activity is
  still missing and could raise them. TT corner only. Standard-cell li1/mcon are not in the psm grid. The met5 straps carry
  almost no current in psm's model, which depends on where psm places the supply sources.
- LAB12, INT05 and REL03 stay PARTIAL: E44 (H1 floorplan trials) and E45 (workload activity) are open.
