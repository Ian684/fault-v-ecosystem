# Hardware handoff

- Codex v1 contract input is hardware commit 78ac5dafed39086dcfbdd36641ed08dff7d4b1d8. See contracts/target.lock.json for per-target artifact and source hashes. The FPGA application was built with fixed ROM. The ASIC UART loader and FPGA demo each have their own contract.
- Claude owns the in-progress research branch. The checked-in G0 report describes a pilot and an indeterminate verdict. For K7, request the owner-approved 2.0 target manifest covering commit, ISA, ABI, boot, numeric, stream and counters, and an approved matching board deployment route.
- For shared research, request the approved primary model and source-group split manifests, plus B0–B11 comparison identity. Keep exploratory CWRU and Speech Commands assets in their pilot scope until the hardware team freezes them.
- Owner and advisor to confirm same-work eligibility, AI-use disclosure and anonymity implications of the public hardware repository with the organizer. See https://www.mxeduc.org.tw/SiliconAwards/.

- K1 implements the existing ASIC UART contract without requesting a hardware interface change. The shared dataset candidate and missing primary identities are in ../baseline/PRIMARY_DATA.md. B0–B2 have a new simulated baseline receipt; keep physical and historical measurements separate.

- K2 aligns intake with the local hardware-team G1 ADR-0010 direction (speech primary at 16 ms; CWRU cross-load secondary). The joint freeze manifest and CWRU usage evidence are pending. Keep held-out test sealed. See ../baseline/PRIMARY_DATA.md for the source check.
