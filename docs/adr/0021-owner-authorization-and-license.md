# ADR 0021 — Owner authorization of 2026-12-10 and the ecosystem license

On 2026-12-10 the owner wrote: 「好，下載 LibreLane 映像跑天線測試／需要我核准或審核的我都授權」. This record states how that authorization is applied.

Applied now:

- The pinned LibreLane image `ghcr.io/librelane/librelane@sha256:02d50f259d483979e126ef188a50f5b61e1d285b9d538312f280b087439b0302` was downloaded and the original antenna test ran unmodified.
- Ecosystem source is licensed under MIT, the license and copyright holder of the owner's hardware repository. Data sets, external cores, toolchains and the hardware checkout keep their own licenses; see THIRD_PARTY.md. Nothing is published: the repository still has no remote configured.

Not applied, because the item to approve does not exist yet or the approval would be premature:

- 2.0 target adoption: no 2.0 target manifest has been issued by the hardware project. It must bind commit, ISA, ABI, boot, numeric, stream and counter contracts and a matching board bundle before it can be adopted.
- Board runs: the board rejects noninteractive SSH keys, so each run needs the owner's interactive login, and the open board rows require the adopted 2.0 target.
- REL05 final approval: FINAL_REPORT is still IN_PROGRESS. Approval applies to the final report once every other required row passes.
- REL02 independent review: authorization does not make a review independent. It needs a reviewer or a separate session that derives findings from raw evidence before reading the conclusions.
