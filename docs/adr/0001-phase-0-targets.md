# ADR 0001 — Frozen v1 profiles and host tooling

Accepted for Phase 0 on 2026-12-03. Pin the full v1 commit by the existing hardware baseline tag and verify its match with the public main. Use separate ASIC and fixed-ROM FPGA profiles because their RTL trees, images and boot routes differ. A single profile would make firmware deployment ambiguous.

Python standard library provides the first contract reader, CLI and independent integer model on the native Windows host. A native simulator rewrite requires workload profiling per the specification. Vivado XSim can read the existing SystemVerilog source without translator edits. Icarus remains useful for suitable unit-level RTL. The first comparison checks retire records, architectural writeback values, halt cause and halt PC. This decision is reversible by adding a tool adapter and preserving the golden and both profile IDs. Tool and run evidence is recorded in the repository evidence directory.
