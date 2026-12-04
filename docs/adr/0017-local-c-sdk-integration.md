# ADR 0017 · Local C SDK integration

Status is accepted for the existing v1 ASIC target as of 2026-12-04.

Expose the shared SDK build as `fv firmware build`. It takes a bounded C file, snapshots the input in a new directory and reuses the existing RV32I startup, linker, initial data materialization and package validator. The result carries the source, contract, ELF, ROM and package identities. Fixed-ROM board targets reject this path. A pre-existing build directory rejects a second build request.

The scenario A program writes initialized capture words into scratch SRAM through DMA and evaluates them using the existing DOT4 wrappers. Its independently computed result is GPIO 14, UART `A` and program status 1. FaultDebug checks the initialized bytes at `main`. The same linked package runs through FaultSim and is re-encoded for the pinned v1 UART RTL. Two RTL boots complete and the boot waveform can be parsed by FaultDebug.

The VCD requires the pinned FaultDebug Python environment. The initial attempt reached two successful RTL boots before waveform parsing stopped because the base interpreter lacked PyVCD. A separate run in the FaultDebug environment passed the full software and RTL chain. Approved 2.0 hardware and physical board verification remain open.

The normal build retains named compilation intermediates so temporary assembler object names cannot enter the ELF string table. The clean-checkout rerun reproduced identical package and UART hashes. [Reproduction receipt](../../evidence/k9-scenario-a-repro-20261204T121244Z-fcdff729/receipt.json)

[Initial recorded attempt](../../evidence/k8-scenario-a-v1-20261204T120748Z-1417caf2/receipt.json) · [Full v1 chain](../../evidence/k8-scenario-a-v1-20261204T120828Z-9ccde073/receipt.json)
