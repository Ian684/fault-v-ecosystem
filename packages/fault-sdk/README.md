# fault-sdk

Target SDK and firmware tools are tracked under SDK01–SDK08.

Build a local C application using the pinned v1 ASIC linker, startup and GNU RV32 toolchain. The output directory must be new. The JSON result binds the input source, ELF and firmware package to their hashes. On Windows the toolchain runs inside WSL: `Ubuntu-D`, or the distribution that `FAULT_V_WSL` names.

```sh
python -B fv.py firmware build --target fv1-asic-core --source examples/scenario-a/main.c --output-dir .tooling/scenario-a
python -B fv.py sim run .tooling/scenario-a/firmware.fvp --target fv1-asic-core
```

The example initializes data, moves two words with DMA, computes two custom DOT4 operations and writes its result to GPIO and UART. The [scenario A receipt](../../evidence/k8-scenario-a-v1-20261204T120828Z-9ccde073/receipt.json) binds the same firmware to simulator replay, debugger and two v1 RTL UART boots.

`fault_v_isa.h` provides the twelve Fault-V 1.0 custom instructions for RV32 C. Packed vector and accumulating results are raw register words. DOT4ACC and MAC16 take the incoming destination value as their first argument and use modulo-32-bit accumulation. Use these wrappers only for a target with the matching pinned custom ISA.

`fault_v_job.h` provides submit, bounded wait and clear for the v1 ASIC DMA and DOT4 engines. The SDK build generates `mmio.h` from the checked target profile. Use zero for the unused second DMA source. The caller owns the engine and buffers through completion. A wait budget counts register polls and a timeout leaves the job active. Retain buffer ownership until completion or an authorized reset. The buffers may be ordinary variables: submit and wait stop the compiler from moving or reusing accesses across the job, so `volatile` is not needed.

The UART-loaded job example checks idle, zero poll budget, invalid count, a hardware overlap error, completion status, progress, copied words and the DOT4 result. [FaultSim and pinned ASIC RTL receipt](../../evidence/k2-job-hal-20261203T131121Z-21919347/receipt.json)

Run `tests/run_job_hal.py --busy` with the usual hardware and Vivado options to check a one-poll timeout with live work on each engine. While busy, submit and clear return `FV_JOB_BUSY`. Further polls recover completion on the original job. [Pinned ASIC RTL receipt](../../evidence/k2-job-hal-20261203T131813Z-74a3c135/receipt.json)

## Fault-V 2.0 user firmware

`fv v2 build` compiles your own C for the locked 2.0 target and rejects any instruction the core does not have. `fv v2 sim` runs the image in FaultSim with an input stream of hex words, one per line. `board-prepare` packs image and input for the device runner; `board-ingest` accepts a returned record only if it names exactly that bundle, the PL identity is the locked one and both boots gave the expected words.

```sh
python -B fv.py v2 build examples/v2-zmmul/main.c --output-dir build/zmmul --target fv2-pynq-k4_75
python -B fv.py v2 sim build/zmmul --input input.hex --target fv2-pynq-k4_75
python -B fv.py v2 board-prepare build/zmmul --input input.hex --mode halt --results 81 --output-dir build/bundle --target fv2-pynq-k4_75
```

This example reads a count n and then n values, and writes 5n + 1 words: 81 for n = 16. `fv v2 sim` also runs a model from `fv v2 compile`, and its `output` is what `board-ingest --expected` needs.

## Offline UART transport for v1 RTL

`fv board capability --target fv1-asic-core` reports `BLOCKED_BOARD` for physical deployment. `fv1-fpga-demo` reports `FIXED_ROM` and rejects generated firmware. The ASIC RTL verifier prepares a packet from a validated FVP in a new directory and checks recorded XSim output offline.

```sh
python -B fv.py board prepare --target fv1-asic-core --firmware PATH_TO_FVP --bundle NEW_DIRECTORY
python -B fv.py board ingest --target fv1-asic-core --bundle DIRECTORY --manifest-sha256 MANIFEST_DIGEST --receipt PATH_TO_RECEIPT --receipt-sha256 RECEIPT_DIGEST --raw-log PATH_TO_XSIM_STDOUT
```

Store the manifest digest from `prepare` and obtain the original receipt digest from the evidence ledger. Ingest verifies the package and ROM identity, exact UART framing, raw log, CRC rejection and per-boot terminal observations. A missing terminal marker produces a failure. If local preparation is interrupted, retain the incomplete directory and prepare in a fresh location. The local verifier requires no network credentials.
