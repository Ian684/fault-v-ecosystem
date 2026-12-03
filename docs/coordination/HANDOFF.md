# Hardware handoff

- Codex v1 contract input is hardware commit 78ac5dafed39086dcfbdd36641ed08dff7d4b1d8. See contracts/target.lock.json for per-target artifact and source hashes. The FPGA application was built with fixed ROM. The ASIC UART loader and FPGA demo each have their own contract.
- Claude owns the in-progress research branch. The checked-in G0 report describes a pilot and an indeterminate verdict. For K7, request the owner-approved 2.0 target manifest covering commit, ISA, ABI, boot, numeric, stream and counters, and an approved matching board deployment route.
- For shared research, request the approved primary model and source-group split manifests, plus B0–B11 comparison identity. Keep exploratory CWRU and Speech Commands assets in their pilot scope until the hardware team freezes them.
- The project owner plans to find an advisor later. Confirm same-work eligibility, AI-use disclosure and anonymity implications of the public hardware repository with the organizer. See https://www.mxeduc.org.tw/SiliconAwards/.

- K1 implements the existing ASIC UART contract without requesting a hardware interface change. The shared dataset candidate and missing primary identities are in ../baseline/PRIMARY_DATA.md. B0–B2 have a new simulated baseline receipt; keep physical and historical measurements separate.

- K2 follows the observations in ADR-0011 and ADR-0012. Speech_c flat uses a 32 ms primary hop in the pre-freeze plan. Paderborn is secondary and CWRU is restricted to the pilot and engineering checks. Keep held-out testing sealed until the shared freeze manifest exists.
- The owner confirmed the proposed Paderborn competition and demonstration use on 2026-12-03. See [the usage record](PADERBORN_PERMISSION.md) for attribution and the scope of confirmation.
- Run `python -B packages/fault-lab/claude_watch.py --hardware ../Fault_V2_Diamond/fault-v --previous PATH_TO_LAST_RECEIPT` before shared tasks, during long upstream runs and at handoff. The checkpoint hashes working metadata and identifies added, modified and removed files. It makes no changes to the hardware repository or to any target pin.
- The B4 initial and matched-structure pure C GAP pilot logs were independently checked for cycle arithmetic and the supplied expected labels. See [B4 audit](../baseline/B4_PILOT_AUDIT.md).
