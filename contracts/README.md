# Fault-V 1.0 target contract

The two JSON snapshots use schema 1.0.0. `target.lock.json` binds each to the hardware commit, schema and ABI version, the SHA-256 of the exact snapshot bytes, and the per-profile origin paths and hashes. `fv.py contract verify --hardware PATH` verifies these inputs from Git objects without checking out a different hardware branch. `fv.py` implements the executable schema checks used in this phase.

Each snapshot covers identity, RV32I decoder and custom instruction encodings, address map, MMIO, accelerator jobs, boot, numeric rules, and features available to a caller. The source map links relative paths and symbols within the pinned commit. `DERIVED_PENDING_RTL_SCOPE` means the interfaces were derived from the cited source. Consult the receipts for specific validated behavior and the report for remaining ambiguities. Whole-profile validation checks schema/lock and semantic constraints.

An ASIC boot frame starts with `46 56 01 00`, then a little-endian 16-bit word count, payload words and little-endian reflected CRC-32 over the payload. The FPGA deployment profile instead boots the ROM bound to its bit/HWH and drives its fixed CNN cases. The CPU RTL smoke injects instruction words at the CPU bus boundary. Its pass is independent of whole-SoC boot and the packaged images.

Breaking versions require review and a new lock. Additive changes have minor versions. Documentation-only fixes use patches. Firmware compatibility follows the full hash and target identity. This phase rejects unpublished or unsupported target identities. A future authoritative hardware update enters staging before the active lock changes.
