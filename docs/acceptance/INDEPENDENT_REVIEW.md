# Independent acceptance review handoff

Review from a clean checkout of the nominated local commit. Begin with the two original specifications, `contracts/specs.lock.json`, and the acceptance requirements. Derive your own findings from the raw files and commands before reading the developer conclusions in STATUS, FINAL_REPORT, or the K-series reports. Check the two specification attachment hashes before using either. Keep a read-only hardware checkout and retain all run failures.

Minimum sample is 20 of the 80 required rows. This proposed 47-row set also includes contract, compiler, certificate, board, and security coverage. Review every main claim in `docs/research/CLAIMS.csv` and add any affected acceptance row whose evidence falls outside this set.

| Scope | Acceptance IDs |
| --- | --- |
| Contract | CT01 CT02 CT03 CT04 CT05 CT06 CT07 CT08 |
| Functional simulator and SDK | SIM06 SIM07 SDK03 SDK06 SDK07 SDK08 |
| Inference and compiler | NN01 NN06 CC01 CC02 CC03 CC04 CC05 CC06 CC07 CC08 |
| Runtime and diagnostics | OS05 DBG04 DBG05 |
| Evidence, certification and measurements | LAB01 LAB04 LAB05 LAB06 LAB07 LAB09 LAB10 LAB11 LAB12 |
| Studio and integration | UI05 UI06 INT01 INT02 INT03 INT04 INT05 INT06 INT07 INT08 |
| Release checker | REL03 |

For each reviewed item, save the two commit pins, acceptance ID, target or scope, receipt ID and digest, source and artifact hashes, the actual command and exit status, independently computed observation, and finding. Flag gaps where proof bounds, board witness, clock, runtime scope, or the measurement denominator are unavailable. Compare to the developer conclusions only after recording your findings.

Run the host, required RTL and integration cases from a clean checkout. For archived board outputs, check the originating deployment and device witness as well as the raw trace. Use both passing inputs and relevant rejection controls from the specification. Return the original findings, any corrected checks, and the rerun results for the affected gates. The implementing session uses this page as a handoff and leaves REL02 to the independent reviewer.
