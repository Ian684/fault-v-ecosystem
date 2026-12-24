# Fault-V Ecosystem

Software for the Fault-V RISC-V processors: simulator, C SDK, neural-network compiler and kernels, small runtime, debugger, evidence tools and a local web workbench. The hardware is in [Ian684/fault-v](https://github.com/Ian684/fault-v).

| Package | What it does |
| --- | --- |
| [FaultSim](packages/fault-sim/README.md) | runs Fault-V 1.0 and 2.0 programs and compares them with recorded RTL |
| [FaultSDK](packages/fault-sdk/README.md) | builds C programs into packages, UART boot images and board bundles |
| [FaultNN](packages/fault-nn/README.md) | INT8 kernels, scalar and with the custom instructions |
| [FaultCC](packages/fault-cc/README.md) | imports networks trained in PyTorch, compiles them, and proves that a 2.0 image computes its model for every input stream and how long it takes at most |
| [FaultOS](packages/fault-os/README.md) | cooperative runtime for several models on one core |
| [FaultDebug](packages/fault-debug/README.md) | breakpoints, trace comparison, waveforms and profiles |
| [FaultLab](packages/fault-lab/README.md) | benchmarks, evidence checks and the release check |
| [FaultStudio](packages/fault-studio/README.md) | local web workbench for all of the above |

Try it without installation: the [online demo](https://ian684.github.io/fault-v-ecosystem/) runs a bearing alarm on the simulated chip in your browser (in Chinese, synthetic vibration).

The results are in the [final report](FINAL_REPORT.md) (Traditional Chinese) and the [acceptance table](docs/acceptance/ACCEPTANCE.csv). `evidence/` keeps the raw record of each run, failed runs included, so the repository is large: about 180 MB to download and 800 MB on disk. `git clone --depth 1` is enough to use it.

## Requirements

Python 3.11 or later, and a RISC-V GCC to build programs (`riscv64-unknown-elf-gcc`; on Windows the one in WSL: `Ubuntu-D`, or the distribution that `FAULT_V_WSL` names). ONNX models and waveforms also need:

```powershell
python -m pip install -r packages/fault-cc/requirements.txt -r packages/fault-debug/requirements.txt
```

The commands below run from the checkout. To get `fv` as a command that works in every folder, install it: `python -m pip install ".[onnx,debug]"`. FaultStudio and FaultLab need the checkout.

## Build a program, run it and replay the trace

Run every command from the repository root. No Vivado, board or hardware checkout is needed here.

```powershell
python -B fv.py firmware build --target fv1-asic-core --source examples/soc-dma/main.c --output-dir .tooling/demo
python -B fv.py sim run .tooling/demo/firmware.fvp --target fv1-asic-core --trace .tooling/demo/run.jsonl
python -B fv.py sim replay .tooling/demo/firmware.fvp --target fv1-asic-core --trace .tooling/demo/run.jsonl
```

`firmware build` compiles, links and packs one C file. An ELF from elsewhere goes through `firmware pack` and `firmware inspect`:

```powershell
python -B fv.py firmware pack --target fv1-asic-core --elf firmware.elf --output firmware.fvp
python -B fv.py firmware inspect firmware.fvp --target fv1-asic-core
```

Output folders and files must not exist yet.

## Bring your own network

A network trained in PyTorch, exported to ONNX, becomes a 2.0 image that is proven to compute the INT8 network for every input, and to be in time for the sensor for every input:

```powershell
python -B fv.py v2 check examples/bearing-alarm/network.onnx --data examples/bearing-alarm/windows.npz --sample-rate 16000 --output-dir .tooling/alarm --target fv2-pynq-k4_75
```

The report says whether the network fits, how many classes differ from the original file, and the longest time of an answer: 0.204 ms for this bearing alarm, which has 16 ms. A network that the hardware cannot run is refused with the reason. [What it accepts](packages/fault-cc/README.md)

The same in the browser: start `python -B packages/fault-studio/serve.py` and open http://127.0.0.1:8766/flow.html. The web workbench is at http://127.0.0.1:8766/.

## Tests

```powershell
python -B fv.py doctor --json
python -B tests/run_unit_tests.py
```

`doctor` lists the tools it finds. Tests that need a missing package, tool or data set are skipped, and the last lines say how many.

## Checks against the hardware

These need a checkout of the hardware repository, and the RTL runs also need Vivado:

```powershell
$hw = '../fault-v'                          # your checkout
$vivado = 'C:/Xilinx/Vivado/2022.2/bin'     # your installation
$gcc = 'riscv64-unknown-elf'                # on Windows: the name or path of the one in WSL
python -B fv.py contract verify --hardware $hw
python -B tests/run_rtl.py --hardware $hw --vivado $vivado
python -B tests/run_soc_dma.py --hardware $hw --vivado $vivado --gcc-prefix $gcc
python -B tests/run_v1_cnn.py --hardware $hw --vivado $vivado
python -B tests/run_external_cores.py --vivado $vivado
```

`run_rtl.py` compares every retired instruction of the CPU RTL with a hand-calculated result and with FaultSim. `run_external_cores.py` reads pinned copies of PicoRV32 and CV32E40P from `.tooling/cores`; the [K1 report](docs/acceptance/K1_REPORT.md) names the revisions. `tests/run_sdk_examples.py` builds the ISA tour in `examples/isa-tour` and compares it with RTL. Paths of the form `E:/Codex/...` in the runbook and in the audit scripts are those of the author's computer.

## Limits and license

What was measured on the board, what was simulated and what was not done is in [Limitations](LIMITATIONS.md). The code is under the [MIT license](LICENSE). Model weights, data excerpts and tool output in `evidence/` keep their own terms, and the bearing models are for non-commercial use only: [third-party notes](docs/THIRD_PARTY.md).

[Architecture](ARCHITECTURE.md) | [Runbook](docs/RUNBOOK.md) | [Compatibility](COMPATIBILITY.md) | [Release notes](RELEASE_NOTES.md) | [Status](STATUS.md)
