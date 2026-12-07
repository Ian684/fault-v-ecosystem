# K4 · FaultOS

The cooperative runtime has bounded dispatch tokens, four fixed task slots, guarded byte workspaces and FIFO mailboxes. The v1 DMA and DOT4 manager validates regions and maintains one hardware lease through completion or drain. Two RTL boots verified ownership, cancellation and stale handle rejection. [Runtime and job evidence](../adr/0013-v1-cooperative-runtime.md)

One firmware ran two trained feature classifiers alone and jointly. Each RTL boot in the balanced mix completed 692 independently checked DOT4 jobs and 1,024 non-AI dispatches. The joint phase includes the scheduler, job setup and execution with prepared input features. Across three mixes, round robin used fewer cycles than priority aging with the same input and output counts. The offline monitor reads completed task, status and memory data from captured receipts. [Two-model test](../../evidence/k4-os-v1-20261204T100346Z-5c0809f7/receipt.json) · [Three matched mixes](../../evidence/k4-os-policy-20261204T101744Z-964cd9ce/receipt.json)

An instrumented variant emitted the ready mask and selected task on GPIO for every joint dispatch. Each of the six mix and policy variants booted twice in v1 RTL. FaultSim produced the same event sequence and an independent replay checked each selection. For all three tasks in every variant, p95 and the observed maximum were two intervening dispatches while ready. The readiness metric excludes time waiting for the hardware engine. The earlier uninstrumented runs provide cycle and memory comparisons. Round robin remains the default. [Waiting audit](../../evidence/k4-os-wait-audit-20261207T042106Z-1ff9407c/receipt.json)

K4 remains in progress. The distinct fault and recovery cases and applicable board coverage are tracked in the matrix.
