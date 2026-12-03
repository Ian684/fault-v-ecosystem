# Hardware handoff

- Codex v1 contract input is hardware commit 78ac5dafed39086dcfbdd36641ed08dff7d4b1d8. See contracts/target.lock.json for per-target artifact and source hashes. The FPGA application was built with fixed ROM. The ASIC UART loader and FPGA demo each have their own contract.
- Claude owns the in-progress research branch. The checked-in G0 report describes a pilot and an indeterminate verdict. For K7, request the owner-approved 2.0 target manifest covering commit, ISA, ABI, boot, numeric, stream and counters, and an approved matching board deployment route.
- Speech has a G1 freeze at hardware commit `120ffe9a58783030d113740dbda75b5306bb59be`. The B0–B11 comparison identity and Paderborn model freeze remain pending. Keep exploratory CWRU in its pilot scope.
- The project owner plans to find an advisor later. Confirm same-work eligibility, AI-use disclosure and anonymity implications of the public hardware repository with the organizer. See https://www.mxeduc.org.tw/SiliconAwards/.

- K1 implements the existing ASIC UART contract without requesting a hardware interface change. The shared dataset candidate and missing primary identities are in ../baseline/PRIMARY_DATA.md. B0–B2 have a new simulated baseline receipt; keep physical and historical measurements separate.

- The frozen primary uses speech_c flat with a 32 ms hop. Codex checked the pinned artifacts and group counts, with no test inference. Use the upstream one-time test results when they are complete and verified. See [shared data intake](../baseline/PRIMARY_DATA.md).
- Paderborn split at `ad1168c` assigns 7/3/6 disjoint bearings to train/tune/test. Its loader length guard rejects 17 named recordings, distributed 5/6/6. Resolve the loader policy with the hardware team before the secondary freeze. Keep all rows and record any approved preprocessing or exclusions.
- The owner confirmed the proposed Paderborn competition and demonstration use on 2026-12-03. See [the usage record](PADERBORN_PERMISSION.md) for attribution and the scope of confirmation.
- Run `python -B packages/fault-lab/claude_watch.py --hardware ../Fault_V2_Diamond/fault-v --previous PATH_TO_LAST_RECEIPT` before shared tasks, during long upstream runs and at handoff. The checkpoint hashes working metadata and identifies added, modified and removed files. It makes no changes to the hardware repository or to any target pin.
- The B4 initial and matched-structure pure C GAP pilot logs were independently checked for cycle arithmetic and the supplied expected labels. See [B4 audit](../baseline/B4_PILOT_AUDIT.md).
