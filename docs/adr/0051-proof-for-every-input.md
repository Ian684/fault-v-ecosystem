# ADR 0051: `fv v2 prove`, a proof for every input of one compiled image

Date: 2026-12-22. Status: accepted. No acceptance row changes.

## Context

A compiled 2.0 image was checked with streams: RTL runs, board runs and random models. Each check covers the streams that ran. A fault that shows only for rare inputs, for example one weight that is off by one, can pass all of them. The owner asked for improvements of high value and depth.

## Decision

`fv v2 prove IMAGE_DIR MODEL` checks one image against its model for all inputs (translation validation). It runs the image once in FaultSim. Next to each register and byte that depends on the input it keeps the exact term: which samples, weights and roundings. `stream_v2.py` runs unchanged on symbols and gives the terms that the outputs must have. Equal terms mean equal outputs for every stream.

- Rounding is a named function of an exact sum. The 64-bit rounding that the firmware does in software is recognised, then compared with the rule for every accumulator that the weights allow (5,228,955 for `pu3_gap`).
- The class is checked for every possible order of the logits, ties included.
- An address, command or device register that depends on the input is refused. So is every operation without an exact rule.
- A difference is shown with a real stream that was run again in FaultSim. Thousands of random streams are evaluated on the two terms at once, which finds differences in one rounding step.

## Checks

- All 12 images of `k7-v2-nn-20261210T144949Z-8bcd8c50` (the ones that ran on the RTL) are proven: 35 to 96 hops, 1 to 40 seconds each.
- Each rule agrees with the CPU model on at least 1,000 random cases (`tests/test_prove_v2.py`).
- Random single-bit faults in the images: no image with a different output was proven, and most got a stream that shows the fault.

## Limits

- One image and one stream length. The hop counter and the 16-bit frame numbers of longer streams are not covered.
- Trusted: `core.py` (compared with Spike), `seq_v2.py` (compared with recorded RTL runs), `stream_v2.py` and the prover. The RTL is not part of the proof.
