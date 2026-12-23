# ADR 0002 — Local demonstration deliverables

The owner added a working FaultStudio demonstration, a locally previewable social showcase page and an operation animation or screen recording to the final scope. These assets live with FaultStudio or the release documentation in this monorepo.

The product interface must use real backend state. Record actual workflows and identify each run by backend, target and receipt. An animation may illustrate control flow or replay recorded activity with its evidence type shown. The showcase can use the same verified material and can be previewed offline. Capture at K6 for the software workflows and refresh with real K8 evidence once available. At K9, verify the showcase, playback and transcript from a clean local checkout and include them in the final report.

Configured remote identity is Ian684/fault-v-ecosystem. The owner requested local-only records. No remote repository creation, pushes, hosted site, social posts, uploads or other public delivery are authorized.

Update 2026-12-23: the owner approved the first pushes of `main` to the public repository. Every further push, tag, release or post still needs the owner's approval.

The initial local workbench and showcase use a verified, reduced VCD snapshot for offline playback. The optional loopback service reopens the original capture through FaultDebug and validates the selected waveform before returning a new result. The local service also steps an SDK firmware through FaultSim and reports its observed output. The build binds the showcase numbers to their experiment receipts. Keep wider compiler and device workflows in the K6 and K8 acceptance checks. [Edge validation](../../evidence/k6-studio-demo-20261204T103507Z-bf7e79f8/receipt.json)
