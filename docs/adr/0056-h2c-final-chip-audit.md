# ADR 0056: Independent audit of the final H2C chip

Date: 2026-12-23. Status: accepted. INT05 stays PARTIAL until LAB04 has run.

## Context

The hardware owner took the H2C core so3 inside the Caravel wrapper ws3 as the final chip (hardware ADR-0039, commit `5d0c8d7`). [ADR 0053](0053-h2c-core-signoff-audit.md) audited the core and wrote down what it could not say: "Record review. The layout itself was not read." A record can be right about the wrong file, or a report can miss what it was not asked for. The final chip therefore gets a second kind of check: we read the netlists and the layout ourselves.

## Decision

`tests/audit_h2c_wrapper.py` runs in under a minute and starts no tool of the chip flow. It has two halves.

**Records.** The checks of the core audit now take the design as a parameter and run on the receipts of the wrapper as well. New are: the constraints, the pin map, the official precheck, the runs with delays and the frozen archive.

**Files.** `tests/layout_compare.py` reads Verilog, SPICE, DEF, GDS, LEF and Liberty with about 450 lines of Python and numpy. The audit uses it for four statements:

| Statement | Result |
|---|---|
| The layout has the wires of the netlist (own LVS) | the netlist that Magic extracted from the GDS and the signed-off netlist are the same circuit: 409,654 cells, 101,330 nets, 1,909,005 pins. The answer is a map in which every pin was checked |
| What was checked is what was timed | the GDS (read by DRC and LVS) and the DEF (timed) hold the same 2,468,814 elements: every cell, via, wire, pin and label, to the nanometre |
| The cells are the official ones | 313 of 322 structures have exactly the shapes of the PDK or of the OpenRAM macro, 8 lost only shapes that were there twice, and one lost a strip of metal (finding 2) |
| The core was not changed | all 80,424 logic cells of so3 are in the wrapper, and all their 223,709 inputs have the same driver. Around them are 82 cells. All 240 outputs of the wrapper were computed from the gates and do what its RTL says |

What the records say, after our checks:

| Topic | Result |
|---|---|
| Timing at 25 MHz, typical | setup +10.483 ns, hold +0.197 ns over the three wire corners |
| Nine corners, plain and with a 5 % derate | all met. Smallest setup 0.347 ns (slow), smallest hold 0.0151 ns (fast) |
| Constraints | the same 56 settings as the template of the shuttle. A Tcl interpreter without files and programs ran both files. The only differences make ours stricter (six exceptions left out), and one fanout rule for synthesis is not used |
| Simulation with delays (core, three corners) | right words in the right cycles at 25 MHz, no timing violation. With a clock that is too fast (10, 20, 30 ns, slow corner) the first answer is wrong |
| Area | die 2920 x 3520 um, standard cells 1,159,800 um2, SRAM 5,121,693 um2, 11,338 flops |
| Supply and current | static drop 3.39 mV and 3.35 mV. Highest current is 59.7 % of the PDK limit, if every wire had the smallest legal width and every via one cut |
| Power | 49.5 mW, a tool estimate |
| Official precheck | 13 checks pass. Two do not: the shuttle refuses OpenRAM macros, and all 264 markers of the BEOL check are inside them |
| Frozen archive | 29 files, 3.1 GB, every hash computed again |

56 changed inputs must each be refused for the right reason in every run: 36 receipts, 9 changed gates or wires in the wrapper, 4 in the netlists and 7 in the layout. One of them moves a single wire by 5 nm.

## Evidence

- `k8-h2c-wrapper-audit-20261223T040605Z-0a62f37b`: passed, the final version of the audit.
- `k8-h2c-wrapper-audit-20261223T040422Z-d85fdd5d`: passed, the version before.
- `k8-h2c-wrapper-audit-20261223T035143Z-b3e59ca5`: failed development run, kept. One of the changed receipts was refused by another check than expected.
- `k8-h2c-signoff-audit-20261223T040700Z-27514d6e`: the audit of the core after its checks got the design as a parameter. The result is the same as in ADR 0053, field by field.

The unit tests of `layout_compare.py` write their own small netlists and GDS files. They found a real error before the first use on a gate with an inverted input: `!A&!B` was computed in the wrong order. The wrapper has no such gate, so no result changed. Of 227 conditions in the module, one can be taken out without a test noticing, and it only avoids work that was done already.

## Findings for the hardware side

1. The hardware's own proof that the wrapper contains the core used the netlist of routing run `h2c_r106`, not the signed-off netlist of so3. Our comparison used the signed-off one and found no difference.
2. The SRAM in the chip is not the unchanged OpenRAM macro. One strip of met2 (0.14 x 42.62 um) in `control_logic_r` is missing. A script of week 25 (`trim_orphan_macro.py`) removed it because it is connected to nothing. The H2C documents name the changed file but do not mention the change.

The hardware side answered both on the same day (its commit `d773ce5`, folder `p5_h2c_identity_20261223T051457Z_bb27e8`). It compared the two netlists: the same 116,562 cells with signal pins and the same nets, only fill, decoupling and tap cells differ. Its H2C documents now name the missing strip, with the same position and size that our layout comparison found.

## Limits

- The chip cannot be submitted as it is, because of the OpenRAM macros.
- We did not run DRC, extraction or timing again. Our LVS starts from the netlist that Magic extracted, and below the cells it relies on the official LVS. The wire delays (SPEF) are not checked by us.
- The simulation with delays covers the core, not the wrapper.
- The SRAM macro has timing data for the typical corner only. 324 slew markers on SRAM pins remain in the slow corner.
- The optional Magic check has two markers beside the simplified outline of an SRAM. We measured the drawn metal: 1.05 um and 1.15 um away, and the rule asks for 0.4 um.
- No silicon. INT05 also needs the external core comparison of LAB04.
