# Local reproducibility runbook

Use a local checkout of the ecosystem and a sibling hardware checkout. The hardware repository is an input. Commands below write build and experiment output into the ecosystem. Windows uses the existing WSL `Ubuntu-D` adapter for GNU RISC-V and Verilator. An installed Vivado `bin` path can run supported XSim jobs. [Toolchain versions](baseline/TOOLCHAIN.md)

```powershell
$hw = '../Fault_V2_Diamond/fault-v'
$vivado = 'D:/Xilinx/Vivado/2022.2/bin'
python -B fv.py doctor --json
python -B fv.py contract verify --hardware $hw
python -B -m unittest discover -s tests
python -B tests/run_sdk_smoke.py --help
python -B tests/run_scenario_a.py --help
python -B tests/run_scenario_b_gpio.py --help
python -B tests/run_os_v1.py --help
```

Open `packages/fault-studio/dist/showcase.html` or `packages/fault-studio/dist/index.html` directly for offline playback. Set up the pinned FaultDebug dependencies for the loopback waveform service. Supply a separate interpreter with the pinned FaultCC requirements for the model panel. The service and browser checks use localhost. [FaultStudio instructions](../packages/fault-studio/README.md)

Use the listed package entry points, then read the matching stage evidence if an operation fails.

| Package | Entry point and scope |
| --- | --- |
| FaultSim | `python -B fv.py sim --help` for run, trace and replay |
| FaultSDK | `python -B fv.py firmware --help` for build, package and inspection |
| FaultNN | `python -B fv.py nn --help` for kernel selection |
| FaultCC | `python -B fv.py cc --help` for ONNX inspection, lowering, export, v1 SDK deployment and artifact verification |
| FaultOS | `python -B fv.py os --help` for status, task and memory views of a receipt |
| FaultDebug | `python -B fv.py debug --help` for scripts, trace differences, waveforms and profiling |
| FaultLab | `python -B fv.py lab --help` for comparisons, PPA, design exploration and release checks |
| FaultStudio | `python -B packages/fault-studio/serve.py --help` for loopback service options |

For a release audit, use the original ecosystem specification attachment as `--spec`. The checked-in specification lock verifies its bytes. The release check returns a nonzero exit while any release gate remains open.

```powershell
python -B tests/audit_ledger.py --spec $spec
python -B fv.py lab release-check --target fv1-asic-core --spec $spec
```

A board run follows a separate approved hardware handoff. The archived G8 verification reads local frozen data and outputs. [Board handoff](coordination/BOARD_HANDOFF.md)

To reproduce the v1 full-model build from a canonical ONNX graph and its pinned raw INT8 tune window, activate the FaultCC Python environment and run:

```powershell
python -B fv.py cc compile $onnx --input $window --mode full --target fv1-asic-core --out .tooling/cc-deploy
python -B fv.py cc explain .tooling/cc-deploy/firmware.fvp --target fv1-asic-core
```

The output directory must be new. Use the K3 evidence to identify the graph, window and toolchain. The second command checks the deployment and companion files against their saved manifest. [K3 evidence](acceptance/K3_REPORT.md)

Run Scenario A with the FaultDebug Python environment that provides pinned `pyvcd`. The integration verifies the captured waveform after the RTL boots.

To regenerate the bounded G3 reachability witnesses on Windows, supply the local WSL checkout that contains the pinned riscv-formal commit and use WSL Yosys. The runner stages the committed harness in the ecosystem and saves fresh SAT logs and VCDs by probe.

```powershell
python -B tests/run_rvfi_reach.py --hardware $hw --riscv-formal /home/anton/fv2_tools/riscv-formal
```

## Local source review archive

Use the exact local Git commit after committing the intended changes. The archive command verifies its file set and every member against the selected Git tree. Keep the archive under `.tooling/` for local review. The separate evidence tree remains the source for experiment replay.

```powershell
$sourceCommit = git rev-parse HEAD
python -B packages/fault-lab/archive_source.py --commit $sourceCommit --output .tooling/fault-v-source-review.zip
```

The source review documents include the local dependency inventory and publication approval requirements. [Third-party inventory](THIRD_PARTY.md)

Use `tests/run_local_release_snapshot.py --help` for the combined local review capture. Supply the locked ecosystem specification, the compiler, debugger and research Python executables, and the browser lock. The command records the exact source commit, verified ZIP digest, embedded source manifest, CycloneDX inventory and raw release checker outcome. [Example receipt](../evidence/k9-local-packaging-20261207T132148Z-1cd9e8cc/receipt.json)
