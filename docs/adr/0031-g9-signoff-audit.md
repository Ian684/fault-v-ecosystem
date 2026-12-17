# ADR 0031 — Review the routed H2 so2 records separately from release approval

2026-12-17 · Local implementation, pending Claude verification

Use `python -B tests/audit_g9_signoff.py` from this worktree with Ubuntu-D available as anton.
The default archive is `/home/anton/fv2_asic/ppa/h2/p860x590k5r/signoff/so2`.
Run `python -B tests/mutate_g9_signoff.py` for the five independent copy mutations.
[Audit receipt](../../evidence/k8-g9-signoff-audit-20261216T235315Z-82294870/receipt.json)

## Provenance and scope

Read Git objects at f319ccc. The archived so2 metadata records build 0f6884dc, script db99bac,
p860x590k5r and dirty paths. The receipt preserves these and the upstream verdict as provenance.
The audit verifies the manifest pin and every member before interpreting the records.
Hardware G09_REPORT.md and ADR-0031 describe E42 and the remaining work.
No sign-off tools were rerun. This is ROUTED evidence for TT at 25 MHz only.

Compare recursive Git path lists and byte hashes via git show, without inspecting the live hardware tree.
The RTL, fw2, G8 board, four bound specifications and reference oracle agree with f7272017.
The compiler matches 5b96f22 with added stride, field width and hidden-size guards.
The later v2/contracts directory and h2t_arch.md are outside the original bound inputs.
The later board manifest matches the ecosystem copy. Keep the current target pin.

## Recompute and limits

The committed checks reports show one max path per RC corner, an empty negative-slack
search at −0.01 ns and electrical counts. They omit hold paths. Require byte-identical
WSL checks reports and pin the six supplemental path reports here on first observation.
Those six hashes have no upstream Git attestation. For each corner check 1,000 max and
1,000 min paths, including the capture edges. Subtract arrival from required for setup
and reverse the subtraction for hold. The separately printed values differ by up to
0.000004 ns. Allow 0.000005 ns for this arithmetic and 0.000001 ns between the
minimum printed slack and the metric. The first run failed at 0.000002 ns
([retained](../../evidence/k8-g9-signoff-audit-20261216T235222Z-42f66308/receipt.json)).
Counts cover reported paths. The audit does not establish exhaustive constraint coverage.
The reports warn about reset_n input delay and list unannotated drivers.

| RC | Setup WS (ns) | Hold WS (ns) |
|---|---:|---:|
| max | 8.398647 | 0.136759 |
| min | 9.112637 | 0.156596 |
| nom | 8.688617 | 0.146192 |

DEF confirms 2644 × 3607 µm and 18 sky130_sram_2kbyte_1rw1r_32x512_8 instances.
The area metric rounds 9,536,908 to 9,536,910 µm². LVS component sums are 0 and
43 (18 net differences, one unmatched net, 24 unmatched pins). DRC and antenna
zeros and the 0.584615 mV worst static drop are tool-reported. Fill log beol=0
is a return code. The hashed BEOL RDB contains zero items in 155 categories.
Apply each layer's limits from `v2/evidence/g9/so2/fill/sliding_density.json`
to its 1,247 windows. All 8,729 bounded windows pass. POLY has null limits.

Keep LAB12, INT05 and REL03 PARTIAL. E41 needs H1 capacity and identity comparison,
E43 average EM, E44 at least three placement trials and E45 activity mapping,
logic/SRAM power and 40/50 MHz sweeps. DSE reconciliation, scenario D and release
attestation remain separate. No silicon claim follows from these records.
