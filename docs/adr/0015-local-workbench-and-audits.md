# ADR 0015 · Local workbench and evidence audits

Status is accepted for the pinned v1 software target. Date is 2026-12-04.

FaultStudio runs the existing compiler and SDK path through the loopback service. The two preset jobs use the frozen speech and Paderborn classification heads from the K3 import. Each job verifies the ONNX source hash, compares against independent expected outputs and packages the generated ELF. The service limits concurrency to one compiler process and verifies exported bytes against the new receipt. FaultDebug opens that job's own package and symbols. The default `tests/run_cc_v1.py` still performs ASIC RTL verification. Studio jobs deliberately select the separate `--sim-only` path, and the interface names its backend.

The task and profiler views invoke the CLI against the hash-checked K4 RTL receipt. The PPA view reads the pinned hardware Git objects and labels the result as historical. The benchmark validator requires compatible precision, output contract, clock and other declared measurement conditions. The available round robin and priority aging runs support a limited matched comparison of two boots. The counts are below the registered statistical threshold.

The release preflight uses the locked specification as the ledger authority and validates local receipts and their referenced bytes. The only supported outcome at this stage is a blocked release. The v2 adoption manifest, independent scope reviews, board witness and H2 linkage still need verification before the candidate path can be enabled.

See [K5 evidence](../acceptance/K5_REPORT.md) and [K6 browser results](../acceptance/K6_REPORT.md).
