# ADR 0020 — Optional v1 DMA staging for dot products

Use the existing SDK DMA job interface to stage word-aligned application DMEM into scratch SRAM, then reuse FaultNN's signed dot arithmetic. The caller provides the scratch address and exclusive ownership of the DMA engine and buffers. A timeout leaves the transfer active until the caller drains it. Check ranges and aliasing before issuing the job.

Automatic dispatch continues to use scalar or packed based on the existing exact-shape measurements. DMA staging is useful when the caller needs a scratch copy and can reserve the engine. Selecting it solely because the target has DMA would ignore transfer, polling and setup costs. The planner exposes the scratch requirement and keeps the absent comparison cost unknown.

Two boots of the final v1 ASIC RTL build produced two DMA reads, two writes and the expected signed dot result of 15 per boot. Invalid unaligned staging and a zero poll budget leave the result unchanged. This example took 2,407 cycles between its GPIO markers. [RTL receipt](../../evidence/k2-nn-v1-20261207T121257Z-379c21fa/receipt.json)
