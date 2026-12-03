# Phase 0 toolchain

- Host Python 3.12, standard library only. See the doctor receipt for exact versions and observed platform.
- Vivado/XSim 2022.2 build 3671981, existing licensed Windows installation. Icarus Verilog 12.0 in WSL Ubuntu-D is an alternative for supported unit-level SystemVerilog.
- RISC-V GCC 13.2.0 from Ubuntu noble/universe `13.2.0-11ubuntu1+12`. SHA-256 of the Debian package is `47d4670801c391c65513e2002a19280c6bbdba158f5a467ac5100bff813de0e3`.
- RISC-V binutils 2.42 from the same source, package `2.42-1ubuntu1+6`. SHA-256 of the Debian package is `d42d42efdaa0563155d0e1263675852255b20864cc525db9265247a5dec2ce30`.
- GCC and binutils are local GPL toolchain programs. The C smoke links with `-nostdlib` and `-nostartfiles`. Download using APT and extract each package with `dpkg-deb -x PACKAGE .tooling/gnu-riscv`. The private directory is ignored by Git. Installed package copyright/license metadata remains with the extracted tools.
- Spike and Verilator were unavailable in the first doctor probes. A board, a ready 2.0 contract and a finished H2 package were outside this run. The Windows probes and any WSL versions are recorded independently of historical Claude receipts.
- The hardware repository uses MIT for its project sources alongside separately licensed device models and tools. The ecosystem publication license and release SBOM require owner review before distribution.
