You are an independent reviewer (read-only). Repository: E:\Codex\fault-v-ecosystem, commit HEAD. Hardware repository (read only, use only `git -C ../Fault_V2_Diamond/fault-v show 20e361e:<path>` and the raw folder ../Fault_V2_Diamond/fault-v/v2/evidence/runs/g10_frozen_20261210T085408Z_e2cd0de).

Question: should acceptance rows LAB04 and LAB11 move from PARTIAL to PASS, and does INT05 correctly stay PARTIAL, on the basis of the G10 evidence?

Material:
- Row requirements and limitations: docs/acceptance/ACCEPTANCE.csv rows LAB04, LAB11, INT05 (requirement and pass_condition columns are the bar; limitations is the claim).
- The governing spec: C:/Users/anton/.codex/codex-remote-attachments/01a23afa-ff95-7a93-805d-af736ba3cc3a/D8CCF077-C251-400C-80DC-34CD29200429/2-Fault-V_Ecosystem_Codex_Development_Spec.md, §11.2 (B0-B11), §15 scenario D, §16.
- The ecosystem recomputation: tests/run_g10_audit.py and evidence/k5-g10-audit-20261212T061456Z-c2c0dc27/ (receipt.json, pairs.json, records.tar.gz, summary.json).
- Hardware: v2/G10_REPORT.md, v2/docs/research/ADR/ADR-0024-g10-registration.md, ADR-0028, ADR-0030, v2/evidence/g10/ at 20e361e.

Do:
1. Independently check the recomputation itself: are the raw records really bound to the pinned hashes; is the warm-up, per-unit median, pairing and bootstrap as registered; recompute at least R01, R03 and the B4/B5 cells yourself with your own short script (run it with .tooling/fault-cc-env/Scripts/python.exe; write nothing to the repo — use a temp dir outside it if you need files).
2. Judge each row strictly against its requirement text: LAB04 (B3 true HW-multiply baseline, B4/B5 >= 2 external cores on a true common workload, RTL + FPGA synth, fixed commit/flags), LAB11 (B6-B10/B11 conditional ablation; >=3 warmups + 30 paired runs, block bootstrap, full test/overhead/failure; unfavourable results reported). Note in particular: external-core comparisons only on 'limited' domains (6 and 9 units), SIM-only, one deterministic run per speaker, B11 absent, OOC-only synthesis for external cores, no board.
3. Check the new limitation text for overclaims or wrong numbers.
Output (final message): a review with verdict per row (PASS supportable / not supportable, with reasons), findings ranked high/medium/low with file:line, and the exact commands you ran with their key outputs. Do not modify any file.
