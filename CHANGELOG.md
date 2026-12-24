# Changelog

## Unreleased

- Add an online demo without installation: `build_site.py` writes the page with FaultSim, the time bound and the proof in the browser. Published at https://ian684.github.io/fault-v-ecosystem/ after every change of `main` that passes the tests (ADR 0061, 2026-12-24).
- Add `fv v2 check` and the FaultStudio page `flow.html`: from a trained network to the answers whether it fits, what changes, whether it is proven and always in time, and then to the PYNQ-Z2. The bearing alarm ran there with every word equal (ADR 0061, 2026-12-23).
- Add `fv v2 time`, the longest time of a hop for every input and however long the program runs, and cycles in `fv v2 sim` for compiled 2.0 models (ADR 0060, 2026-12-23).
- Add `fv cc import`: a network trained in PyTorch, floating point or QDQ, becomes the INT8 network that FaultCC compiles, with a report of the difference. New example `bearing-alarm` (ADR 0059, 2026-12-23).
- Install with `pip install .` and use `fv` in every folder. GitHub runs the tests on Ubuntu and Windows for every change (2026-12-23).
- Test a fresh download of the public repository. Output folders may be nested, FaultStudio builds networks without an existing `.tooling`, and unit tests that need a missing package or the author's archives are skipped. New README, a plain MIT `LICENSE`, and the terms of the model weights and data excerpts in `docs/THIRD_PARTY.md` (2026-12-23).
- Push `main` to the public GitHub repository, as the owner asked (2026-12-23).
- Close the ecosystem: the owner attested the 15 board runs behind the ledger and approved the final report (`ECOSYSTEM_COMPLETE`, 2026-12-23).
- Move both 2.0 targets to the firmware with the corrected sample counter and repeat all their evidence, in simulation and on the PYNQ-Z2 (ADR 0058, 2026-12-23).
- Record the owner's board attestation. All 80 required rows pass and the release check decides `RELEASE_CANDIDATE` (ADR 0047, 2026-12-23).
- Compare six baselines with the 2.0 SoC on 30 ECG patients, in simulation and on the PYNQ-Z2. LAB04 and INT05 pass (ADR 0052, ADR 0057, 2026-12-23).
- Audit the final H2C chip from its files: own LVS, own comparison of the whole layout, cells against the PDK (ADR 0056, 2026-12-23).
- Repair the release profile and archive the source with Git's own reader. The complete profile passes on a clean checkout in about 5 minutes (ADR 0055, 2026-12-23).
- Add `fv cc compile --backend engine`, `fv cc run`, and a clock for FaultSim on `fv1-asic-core` (ADR 0054, 2026-12-23).
- Write the LAB04 registration draft with its locked runner and audit (ADR 0052), and audit the H2C core sign-off (ADR 0053, 2026-12-23).
- Add `fv v2 prove`, a proof that one compiled 2.0 image equals its model for every input (ADR 0051, 2026-12-22).
- Run compiled 2.0 models in FaultSim, one command for all unit tests, and a test for every refusal of the release gate (ADR 0050, 2026-12-22).
- Scan all packages, and add random tests of the compiler and the simulator against independent references (ADR 0049, 2026-12-22).
- Cover board runs behind cited re-audits in the board attestation, and show the owner each run's date, content and recorded consent. The owner approved the format (2026-12-22).
- Add the board attestation format and check, the release rehearsal, a relay rehearsal on Linux, the Studio release panel, 2.0 results on the showcase page and ARCHITECTURE.md (2026-12-22).
- Pin Fault-V 1.0 and record separate ASIC and fixed-ROM FPGA hardware contracts.
- Add the host and RTL verification entry points, acceptance ledger, handoff and append-only run receipts.
- Compile and compare an initial C example using the RISC-V GNU toolchain, the independent CPU subset and the pinned ASIC CPU RTL.

- Add the ASIC UART/DMA vertical slice, external RTL doctor and fresh v1 B0–B2 reproduction.
- Extend the RV32I CPU model and add the two-profile directed and independent Spike comparisons.
- Add validated .fvp packaging, trace replay and snapshots, and the freestanding SDK ISA tour.
