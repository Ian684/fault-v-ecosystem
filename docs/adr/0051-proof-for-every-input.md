# ADR 0051: `fv v2 prove`, a proof for every input of one compiled image

Date: 2026-12-22. Status: accepted. No acceptance row changes.

## Context

A compiled 2.0 image was checked with streams: RTL runs, board runs and random models. Each check covers the streams that ran. A fault that shows only for rare inputs, for example one weight that is off by one, can pass all of them. The owner asked for improvements of high value and depth.

## Decision

`fv v2 prove IMAGE_DIR MODEL` checks one image against its model for all inputs (translation validation). It runs the image once in FaultSim. Next to each register and byte that depends on the input it keeps the exact term: which samples, weights and roundings. `stream_v2.py` runs unchanged on symbols and gives the terms that the outputs must have. Equal terms mean equal outputs for every stream.

- Rounding is a named function of an exact sum. The 64-bit rounding that the firmware does in software is recognised, then compared with the rule for every value that its sum can have with these weights. A recognised rounding stays usable as a function of its sum, because the compiler removes comparisons whose result is always the same.
- The class is checked for every possible order of the logits, ties included.
- An address, command or device register that depends on the input is refused. So is every operation without an exact rule.
- A difference is shown with a real stream that was run again in FaultSim. Thousands of random streams are evaluated on the two terms at once, which finds differences in one rounding step.

## Checks

- All 12 images of `k7-v2-nn-20261210T144949Z-8bcd8c50` (the ones that ran on the RTL) are proven: 35 to 96 hops, 1 to 40 seconds each.
- Each rule agrees with the CPU model on at least 1,000 random cases (`tests/test_prove_v2.py`).
- `tests/fuzz_prove_v2.py`, evidence `prove-v2-20261222T172639Z-f405d3ec`:
  - 40 random networks, 137 images from the real compiler and GCC: all proven. The first version proved only 2 of the first 8 networks. The images showed machine code that the recorded ones do not have: two classes compared without a branch, stores between two output words, roundings with one side of a comparison removed.
  - 12 planted compiler and firmware faults: each one is refused, with a stream that shows it.
  - 160 images with one random bit changed: 126 got a stream that shows the fault, 22 got neither a proof nor a stream, 12 were proven. The 12 also agree with the reference on random streams. No image with a different output was proven.
- Two of the random images are kept as unit tests (`tests/data/prove_v2_images.json`).

Follow-up 2026-12-23 (new firmware, [ADR 0058](0058-repin-fixed-firmware.md)): the new pin changed the two `fast_gap`
images, so the proofs above do not cover them. All 12 images of `k7-v2-nn-20261223T094515Z-ba8ad617` are proven again in
`prove-v2-20261223T100411Z-535533c4`; the other ten are byte for byte the same as before, and the second target runs the
same 12 images. The random part was repeated too: 137 of 137 images proven, 12 of 12 planted faults found with a stream, and
of 160 images with one changed bit 124 got a stream, 20 neither, and 16 were proven and agree with the reference on random
streams.

## Limits

- `NOT_PROVEN` means that no proof was found, not that the image is wrong.
- One image and one stream length. The hop counter and the 16-bit frame numbers of longer streams are not covered.
- Trusted: `core.py` (compared with Spike), `seq_v2.py` (compared with recorded RTL runs), `stream_v2.py` and the prover. The RTL is not part of the proof.
