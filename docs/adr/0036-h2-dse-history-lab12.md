# ADR 0036: H2 DSE history reconciliation and LAB12

- Date: 2026-12-17
- Status: accepted
- Evidence: `evidence/k8-h2-dse-history-20261217T074905Z-f7dfccb7` (exit 0, 6/6 controls, 2 findings)
- Upstream: hardware `ce62832`, `v2/asic/h2/G9_ROUTING_HANDOVER.md` ("History (all runs kept)"), read through git

## Context

LAB12 asks for the following, without presenting the result as a sign-off:
- the H2 report's identity, area, STA, DRC, LVS and energy limits;
- every receipt of Claude's DSE;
- recomputation from raw evidence, or an independent audit of it.

The physical side is now covered:
- the G9 sign-off audit (ADR 0031): STA, LVS totals, density, archive hashes, and die and core area;
- the H2 identity lock (ADR 0032);
- E41 and E43 (ADR 0033);
- E44 and E45, including energy (ADR 0035).

One part was still open: the DSE history, meaning the implementation rounds p860x590, k … k6 and the ECO rounds. They
had been checked only through 4 marker snapshots.

## Decision

`tests/audit_h2_dse_history.py` and `tests/h2_dse_wsl.py` check every history-table claim two ways:
- the claim's token must be in its table row at `ce62832`;
- the value is recomputed from the raw log in the WSL ppa tree. That means the DRT violation series, the OpenROAD ERROR
  codes, and the stop/kill markers. Every log is hashed.

This covers 25 logs and markers. k5r is the sign-off lead and is already covered by ADR 0031.

**Matches: 20 of 22 claims.**
- p860x590: 160 plateau, ECO 93.
- k: DPL-0033.
- k2: 229 plateau; k3 was aborted with no route log.
- k4: 26 at position 36; ECOs 1,108 and 237 (table says ~240).
- k4g: GRT-0116.
- k5: 0 at position 32, then the 162,044 restart.
- k5a: 36,369 at position 10.
- k5 ECO: 1,469 plateau and 3,199 plateau.
- k6: 187 plateau after 50 passes.
- k5 ECO r5: DRT-1231; r6 stopped by hand.
- k5j: 0 after 51 passes; ECO r1 at 387, r2 at 3,498.

**Findings: 2.** Both are documentation errors in records of failed runs and do not affect the sign-off.
1. k5's table cell says "2,226 when a reboot killed it". The log continues past 2,226 to 2,144 and then 3,981, and that
   last pass was still running when the run was killed. The hardware's `KILLED_BY_REBOOT.txt` repeats 2,226.
2. "k5 eco r1-r2: 1,483 (reboot)": eco r1 ends at 1,487, and 1,483 does not appear in r1 or r2.

**Observation.** The table counts DRT iterations two ways:
- k4, k5 and k5a give a 0-based position, where 0 is the initial route;
- k5j's "iter 51" and k6's "iter 50" are the number of passes.

**Controls.** Each of these is detected: a moved zero, a changed last value, a removed error code, an extra pass, a
missing log, and a claim missing from the table.

**LAB12 becomes PASS.** Every part of its pass condition is now recomputed here from raw evidence:
- identity;
- area;
- STA;
- LVS totals;
- energy;
- the DSE history.

DRC, antenna and static IR remain tool reports (ADR 0031).

The row keeps these limits:
- ROUTED evidence at TT only (SS fails at 25 MHz);
- 50 MHz not met;
- SRAM power per clock;
- no silicon;
- the findings above (see the correction below: only the k5 one was a hardware error).

## Correction (same day)

Finding 2 was mine, not the hardware's. 1,483 does appear in `p860x590k5/eco/r1.log`, as the in-progress line
"Completing 40% with 1483 violations" of the pass the reboot killed. The first scan read only completed passes. Finding 1
stands: k5 went on past 2,226 to 2,144 and then 3,981, and the kill came during the next pass, at 40%.

The hardware corrected its table in `dd950df`:
- it gives both figures for k5 eco r1;
- it gives the k5 kill point;
- it adds the iteration-convention note.

`tests/h2_dse_wsl.py` now also reports the in-progress count after the last completed pass, and the audit checks killed
runs at that point. The rerun against `dd950df` is `evidence/k8-h2-dse-history-20261217T075717Z-983208fb`: exit 0,
24/24 claims match, 6/6 controls detected, no findings. The first run (`…074905Z-f7dfccb7`) is kept.

## Consequences

- E rows: 72 PASS and 8 PARTIAL.
- INT05 and REL03 stay PARTIAL.
- The two findings go to the hardware session as information. The hardware documents are theirs to correct.
