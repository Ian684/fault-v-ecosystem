# K4 · FaultOS

The cooperative runtime has bounded dispatch tokens, four fixed task slots, guarded byte workspaces and FIFO mailboxes. The v1 DMA and DOT4 manager validates regions and maintains one hardware lease through completion or drain. Two RTL boots verified ownership, cancellation and stale handle rejection. [Runtime and job evidence](../adr/0013-v1-cooperative-runtime.md)

One firmware ran two trained feature classifiers alone and jointly. Each RTL boot in the balanced mix completed 692 independently checked DOT4 jobs and 1,024 non-AI dispatches. The joint phase includes the scheduler, job setup and execution with prepared input features. Across three mixes, round robin used fewer cycles than priority aging with the same input and output counts. The offline monitor reads completed task, status and memory data from captured receipts. [Two-model test](../../evidence/k4-os-v1-20261204T100346Z-5c0809f7/receipt.json) · [Three matched mixes](../../evidence/k4-os-policy-20261204T101744Z-964cd9ce/receipt.json)

K4 remains in progress. Expand the distinct fault and recovery matrix and capture per-task waiting quantiles for the policy comparison.
