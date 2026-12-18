# ADR 0037 — LAB10 model-integrated SIM certificate replay

2026-12-18 · Proposed for integration by Claude

## Decision and evidence boundary

Use the registered G10 B8 dense and B9 streaming cells on C08, with SEQ_CERT and SEQ_CSCHEME both set to 1. The [recording inventory](lab10-recording-inventory.md) separates archived observations from reconstructed values. The installed k4_75 has SEQ_CERT=0 and remains outside this result.

Use the G10 freeze for the model, run order, firmware, testbench and RTL. Read the later raw run from its separate Git object. The 45 existing quantized test streams are external inputs. Their SHA-256 values, the three model hashes and each raw record hash are in [audit.json](../../evidence/k8-lab10-cert-20261218T040257Z-f326aa2e/audit.json). The earlier handoff receipt dated December 12 observed 2b12b59. The December 17 handoff describes later H2T work. Neither changes the G10 pins. The shared ecosystem main was clean at 9d1f6ae during the initial check.

## Independent method

1. Build causal sample patches in time order, reverse the kernel taps, stride from the end of each first complete stride and zero-pad each layer independently. Gather 32 frames per window. Use signed 64-bit integer operations with conservative partial-sum bounds, positive half-up rounding after ReLU-equivalent negative elimination and saturation at 127.
2. Compute FC1 twice. The exact pass uses frame values. The upper pass multiplies each frame maximum by the sum of positive weights in that frame. Apply the same bias and requantization. Compute full FC2 logits independently, including the first-index tie rule.
3. At each checked prefix, sum exact terms for consumed units and min/max products over [0,U] for each remaining unit. Pad absent classes at −2²² and check the 24-bit interval width. Only a lower endpoint strictly above every rival upper endpoint certifies. A tied maximum requires fallback. This uses direct sums and no implementation checker, status-derived oracle or incremental RTL arithmetic.
4. The scratch build uses the pinned compiler and firmware solely to drive the DUT. Verilator 5.020 requires removing two unused default input initializers on explicitly connected sensor ports. The testbench uses a fixed sensor array and a bounded completion loop. A passive observer samples epoch, FC1 multiplier and shift, ordered maxima, hidden steps and every completed interval scan. Compare each to the independent computation, then check the output framing, status, class and sentinel words or fallback logits. B8 starts each hop with another EPOCH after boot. B9 keeps epoch 1. The host binds each scan to its step and each output to its hop. No separate round-ID register is assumed.

## Results

| Population | Observations |
| --- | --- |
| 306 registered flat records | 120 speech capacity rejections at hops 1024 and 2048, 186 executable records |
| 53,136 archived hops | 53,084 certified, 52 fallback, all at reported step 16, zero disagreements |
| Fresh RTL, first four hops of unit 0 for every runnable cell | Both baselines on Fault9 hop 128, speech hops 256 and 512, Paderborn hops 32, 64, 128 and 256 |
| Additional Paderborn unit 1, hop 64 | 18 hops per baseline including a full window and the tied first output [27, −338, 27]. Both returned class 0 and valid logits with status 0x00100043. |
| Combined fresh sample | 92 hops, 90 certified and two fallback, 1,564 scans including step zero, zero disagreements |

The [receipt](../../evidence/k8-lab10-cert-20261218T040257Z-f326aa2e/receipt.json) records ten rejected controls. Mutations cover stale epoch, quantization shift, wrong scan step, forged U, interval and verdict. Directed cases cover a certified tie, wrong tie winner and signed 24-bit and 32-bit overflow.

## Limits and reproduction

The fresh run samples internal state. Only the archived class, decision and step are available for the whole population. All reported decisions used 16 steps, even where earlier intervals already proved a winner. This gives no early-abort coverage, formal proof, board result or performance claim. GAP cells lack flat FC1, and the capacity failures remain recorded. No acceptance or hardware contract change is made here.

Run `python -B tests/audit_lab10_cert.py --verify evidence/k8-lab10-cert-20261218T040257Z-f326aa2e` for read-only replay with the pinned Git objects and stream cache. Omit the option to generate a fresh run with Ubuntu-D, Verilator and the RISC-V toolchain.

## Integration note (Claude, 2026-12-18)

Drafted by Codex (gpt-6.3-astra, an AI tool). Claude reran the fresh RTL audit before merging: k8-lab10-cert-20261218T041529Z-e17cc835, exit 0, same totals (53,136 hops, 53,084 certified, 52 fallback, 0 mismatches, 10 controls rejected).
