# Local Spike build

- Spike source `5d6a5a45bbd7f1065737ae48fda93f6a7dbf8381`. [Upstream Spike](https://github.com/riscv-software-src/riscv-isa-sim)
- Berkeley SoftFloat gitlink `afdc157e71f0d97508301ac0965defead49c679b`. [Upstream SoftFloat](https://github.com/ucb-bar/berkeley-softfloat-3)
- Use Windows Git with `core.autocrlf=false` for both source archives, then extract both into the WSL-accessible workspace on E:. Place SoftFloat in the source's `berkeley-softfloat-3` directory. Configure from a separate directory with `../spike-lf/configure --without-boost` and build with `make -j8 spike`. The local build uses Ubuntu-D, g++, Make and dtc.
- The first process invocation was attempted while the linker still held the target file. The next invocation caught GNU ld mapping an implicit ELF header page before the test memory. Both failed receipts remain under evidence. The registered runner now uses an explicit PT_LOAD segment at 0x80000000 and bounds execution with `--instructions`.
- `spike-binary.stdout` contains the SHA-256 of the executed binary. The raw commit stream is retained losslessly as `spike.trace.gz`. Only the identified workload range counts, after the Spike reset trampoline.
