# ADR 0015 · Local workbench and evidence audits

Status is accepted for the pinned v1 software target. Date is 2026-12-04.

FaultStudio runs the existing compiler and SDK path through the loopback service. The two preset jobs use the frozen speech and Paderborn classification heads from the K3 import. Each job verifies the ONNX source hash, compares against independent expected outputs and packages the generated ELF. The service limits concurrency to one compiler process and verifies exported bytes against the new receipt. FaultDebug opens that job's own package and symbols. The default `tests/run_cc_v1.py` still performs ASIC RTL verification. Studio jobs deliberately select the separate `--sim-only` path, and the interface names its backend.

The task and profiler views invoke the CLI against the hash-checked K4 RTL receipt. The PPA view reads the pinned hardware Git objects and labels the result as historical. The benchmark validator requires compatible precision, output contract, clock and other declared measurement conditions. The available round robin and priority aging runs support a limited matched comparison of two boots. The counts are below the registered statistical threshold.

The release preflight uses the locked specification as the ledger authority and validates local receipts and their referenced bytes. The only supported outcome at this stage is a blocked release. The v2 adoption manifest, independent scope reviews, board witness and H2 linkage still need verification before the candidate path can be enabled.

See [K5 evidence](../acceptance/K5_REPORT.md) and [K6 browser results](../acceptance/K6_REPORT.md).
## Scenario D report extension

The workbench uses the allowlisted local service to read the independently audited G6 and G7 snapshots. It checks the pinned receipts and all referenced local artifacts on each request. Embedding editable copies of the audit summaries in the website would make them harder to track against the original evidence. The panel displays cycle medians and the scoped FPGA frontier alongside the disjoint-window and estimated-latency limits. [Browser check](../../evidence/k6-studio-demo-20261207T103123Z-eff86fe6/receipt.json) · [Modified-copy controls](../../evidence/k8-studio-d-negative-20261207T103144Z-ea60db51/receipt.json)

Scenario D displays the pinned G10 SIM recomputation and the independent PYNQ-Z2 K4_50 board recomputation for the primary speech cell. The service checks the pinned receipts and artifacts on each request. The SIM view shows the recomputed pair statistics and verdicts and identifies the class-only comparison for certified B8/B9 hops. Chromium checked both views against the audit artifacts. The modified-copy controls rejected the SIM receipt, summary and pairs files and the board receipt and audit files. [G10 SIM audit](../../evidence/k5-g10-audit-20261212T062506Z-794d17ec/receipt.json) · [G10 board audit](../../evidence/k8-g10-board-audit-20261212T145559Z-e9875c7f/receipt.json) · [Studio verification](../../evidence/k6-studio-g10-20261212T171923Z-41396cbc/receipt.json)
