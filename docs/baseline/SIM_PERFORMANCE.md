# FaultSim validation and timing scope

FaultSim reports retired instructions and functional transactions. It returns a null cycle count. Job completion uses the functional status-read policy. The standalone RTL harness sends each generated program over the pinned ASIC UART and compares architectural retirements, terminal state, UART bytes and request-level DMA/DOT4 events. It includes disjoint jobs and a cross-engine conflict. A bounded wait lets jobs settle before status is read. Busy-cycle traces, cross-engine bus ordering, reset during an in-flight job and physical board behavior are outside this comparison.

The 160 distinct programs span ten families and compare 26,838 retired instructions, 160 UART bytes, 2,908 accelerator/DMA requests and 160 terminal states without a mismatch. These are separate from the 744 historical stream cases rerun in the original RTL suite. The historical rerun includes the vector corpus available at the pinned commit, both historical stream modes and the original runner. Board-only measurements and the unfinished v2 B0–B11 identity are unavailable to this run. [ASIC differential](../../evidence/k2-soc-programs-20261203T130618Z-a3ec8a14/receipt.json) · [Historical stream rerun](../../evidence/v1-stream-20261203T090554Z-f63c73e7/receipt.json)

The v1 kernel profiles use pinned ASIC RTL cycles between GPIO markers, including the API call, packing and tails. This benchmark ran on fixed data and an RTL-only UART divisor. Its measurement excludes boot and post-call verification. It supplies measured kernel counts and leaves other shapes and targets with unknown timing.

| Operation and shape | Scalar RTL cycles | Packed RTL cycles |
| --- | ---: | ---: |
| Dot length 16 | 12,073 | 1,576 |
| Dense 12 inputs, 3 outputs | 34,708 | 4,599 |
| Conv1D 8 frames, 4 inputs/frame, 3 taps, 2 filters, stride 2, valid | 82,271 | 18,621 |

[Nine-shape RTL measurement receipt](../../evidence/k2-nn-bench-20261203T113416Z-fad63f61/receipt.json)
