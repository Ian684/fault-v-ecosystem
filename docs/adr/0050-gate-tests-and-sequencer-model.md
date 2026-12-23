# ADR 0050: tests for every refusal of the release gate, a model of the 2.0 sequencer, and a fix in the job driver

Date: 2026-12-22. Status: accepted. No acceptance row changes.

## Context

After ADR 0049 five items were open: a faster and stricter unit suite, the speed of `release-check`, a fixed WSL name, refusals of the release gate that no unit test covered, and code that nobody had reviewed (`v2_bound`, `v2_bound_h2t`, `fault_v_job.h`). The owner asked for all five (「五項全做」).

## Decision

1. `tests/run_unit_tests.py` runs every test module in its own process, several at a time. A module can no longer pass because another one ran first.
2. `release-check` resolves each evidence folder once instead of each file. Threads were measured and not used: they did not help when the files were not in the Windows cache.
3. The environment variable `FAULT_V_WSL` names the WSL distribution that builds firmware. The default stays `Ubuntu-D`.
4. `tests/mutate_refusals.py` takes one condition at a time out of a checking module and fails unless a unit test notices. It runs after each change of a gate (RUNBOOK "After a change of a gate").
5. A run is refused when its receipt records no result, or records a failure only inside `results` or `tools`. Evidence of level `BOARD` always goes through the board check.
6. `packages/fault-sim/seq_v2.py` models the 2.0 sequencer and its dot engine, written from the RTL of `f7272017`. `fv v2 sim` now runs images from `fv v2 compile`. A command acts at once: there are no cycles, and registers that are not modelled fault.
7. `tests/fuzz_v2_bound.py` uses this model to review the vendored compiler and firmware by execution.
8. `fv_job_submit` and `fv_job_wait` keep the compiler from moving or reusing buffer accesses across a job.

## Result

- Unit suite: 95 s to 17 s on Windows, 76 s to 23 s in WSL.
- Gate: 154 of the 291 conditions in `release_check.py` had no unit test. Now all 279 are noticed (three only in WSL, one only on Windows), also in `board_attestation.py`, `evidence_index.py` and `run_schema.py`.
- Sequencer model: all 24 recorded RTL runs of compiled models, 4,560 output words on two targets, are repeated exactly.
- Vendored compiler and firmware: 100 random networks, 349 runs, 2,967 hops, no mismatch with `packages/fault-nn/stream_v2.py`; both targets' images are equal; 12 of 12 planted faults are caught (`fuzz-v2-bound-20261222T133843Z-ab70d825`).

| Found | Result |
|---|---|
| `fv v2 compile --target fv2-pynq-h2t-k4_62` always ended with `KeyError('stream')`: this manifest leaves two sections to the first target, and only the test helper filled them in. | Fixed in `fv.py`, now shared with the tests |
| `v2 board-ingest --expected` tells the user to get the words from `fv v2 sim`, which refused compiled models. | Fixed by the sequencer model |
| `fault_v_job.h`: with ordinary buffers GCC kept a value read before the DMA wrote it. An example with three rounds added 0 instead of 603. Our own examples used `volatile` and hid it. The register sequence agrees with `fault_v_job_regs.sv`. | Fixed in the driver, with a test that fails without the fix. Seven runs on the v1 RTL repeated: `k2-job-hal-20261222T132737Z-832dc46f` and `…132825Z-077008b1`, `k2-nn-v1-20261222T132825Z-c5693a2f`, `k4-os-v1-20261222T132929Z-35cc6554`, `…132929Z-074c4037` and `…133027Z-fc134a78`, `k8-scenario-a-v1-20261222T132930Z-d2392340` |
| The bound firmware counts samples in 32 bits. After 2^32 samples `fast_gap` gives wrong classes without an error, and a total stride that is not a power of two ends in `BADCMD`. The default variant with a power-of-two stride is exact. | Shown by running it. The files are bound by hash, so the limit is written to `image.json` (`restart_before_samples`) and reported to the hardware project |

## Limits

- The sequencer model was written from the RTL by the same project. The recorded RTL runs are the independent check. They contain no sequencer error; the error rules are tested one by one against the RTL text.
- 2^32 samples are 74 hours at 16 kHz. Our recorded streams have at most 4,096 hops, so no recorded result is affected.
- Certified heads are not modelled: neither locked bitstream has them.
- `fault_v_job.h` is our own file. An earlier note called it a copy of a hardware file.

## Reproduction

```powershell
python -B tests/run_unit_tests.py
wsl -d Ubuntu-D -u anton --cd /mnt/e/Codex/fault-v-ecosystem --exec python3 -B tests/fuzz_v2_bound.py
python -B tests/run_job_hal.py --hardware $hw --vivado $vivado --busy
```

## Follow-up (2026-12-23)

The hardware project fixed the sample counter and issued both target manifests again. We pin them since [ADR 0058](0058-repin-fixed-firmware.md): no image needs a restart, and `restart_before_samples` is gone from `image.json`.
