# ADR 0045: activate the second 2.0 target fv2-pynq-h2t-k4_62

Status: Accepted (2026-12-19). The owner asked for it in chat: 「新目標上板，通過後設成可用」.

## Context

ADR 0041 staged `fv2-pynq-h2t-k4_62` (hardware `80e8693`, contract `52f4c761…`) and, like ADR 0025, left activation
to its module receipts plus an owner board session. Both now exist:

- RTL on this target (ADR 0042, 0043): SDK `k7-v2-sdk-20261219T140215Z-5a1977c4`, NN/CC
  `k7-v2-nn-20261219T140440Z-b849c0bb`, OS `k7-v2-os-20261219T140311Z-b37be502`, OS-seq
  `k7-v2-os-seq-20261219T140658Z-2acc8373`, Debug `k7-v2-debug-20261219T140423Z-91b6d9b7`, Lab mutations
  `k7-v2-mutations-20261219T141351Z-74a216bf`, INT04 `k8-v2-int04-20261219T150141Z-9d5966e7`, O02
  `o02-board-path-20261219T145639Z-396e8c52`.
- Board (ADR 0043 runner, ADR 0044 transport): `k8-v2-h2t-board-20261219T153535Z-f86e7e3a`, BOARD_MEASURED, 20/20
  cases PASS with two boots each (SDK, 12 NN variants, 3 OS policies, OS-seq, INT04 interleaved and solo, O02).
  The first attempt `k8-v2-h2t-board-20261219T152950Z-6583c48f` stopped after 8 passing cases on a receipt name the
  runner rejected (driver bug, fixed in `7add5c2`) and is kept.

## Decision

1. `contracts/target.lock.json` marks `fv2-pynq-h2t-k4_62` `ACTIVE` with an `activation` block naming this ADR, the
   board receipt and the RTL receipts, each pinned by SHA-256. `fv` re-verifies them on every use, as for k4_75.
2. `fv2-pynq-k4_75` stays the default target; its entry is unchanged. The second target is still chosen explicitly
   (`--target fv2-pynq-h2t-k4_62`), but no longer needs `--allow-staged-target`.
3. Not adopted, as on k4_75: certified/class-only output, B7, joint/adaptive policies, the v1 DMA/DOT4 job HAL.
4. The release target and FINAL_REPORT are unchanged; any FINAL_REPORT wording about this target needs the owner's
   re-approval.

## Follow-up (2026-12-20)

FINAL_REPORT was unchanged at activation; the revision recording INT04, REL01 and this activation was approved by the owner on 2026-12-20 (`evidence/owner-approval-20261220-rel05-int04-rel01`). A second relay session the same day ran the 20 cases again (`k8-v2-h2t-board-20261220T052907Z-034385cb`, 20/20 PASS). The spec §2 differences from H2 are tracked in ADR 0046.
