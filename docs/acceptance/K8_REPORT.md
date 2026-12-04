# K8 · Integration evidence

## Scenario A · General developer

FaultSDK built a new C program from the standard command line. The same package replayed in FaultSim, stopped at `main` in FaultDebug and matched the expected UART, GPIO and DMA observations in two pinned v1 ASIC RTL boots. The debugger verified eight initialized bytes and a single step. The RTL bench rejected a bad CRC and its captured waveform was parsed again. [Source](../../examples/scenario-a/main.c) · [Run receipt and tool logs](../../evidence/k8-scenario-a-v1-20261204T120828Z-9ccde073/receipt.json)

```powershell
.tooling/fault-debug-env/Scripts/python.exe -B tests/run_scenario_a.py --hardware ../Fault_V2_Diamond/fault-v --vivado D:/Xilinx/Vivado/2022.2/bin
```

Scenario A remains partial. The remaining chain requires an approved 2.0 programming path, physical-board receipt and independent results verification. The registered B–D scenarios remain in the fixed acceptance matrix.

The clean checkout exposed random GNU assembly object names in the ELF string table. The SDK now uses fixed object names. Two independent builds from the same commit produced matching FVP, ROM and UART hashes, and each booted twice in v1 RTL. The same checkout ran 29 host tests on Windows and 29 in WSL Ubuntu. [Earlier ELF difference](../../evidence/k9-sdk-strtab-20261204T121229Z-98564840/receipt.json) · [Reproduction](../../evidence/k9-scenario-a-repro-20261204T121244Z-fcdff729/receipt.json)
