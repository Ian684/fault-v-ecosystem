# Third-party components and evidence

The local CycloneDX inventory captures installed FaultCC and FaultDebug Python packages, the three core Python research libraries used for training and audit, and the Playwright package from the browser QA lock. It records declared license metadata where available. Python itself, node, Chromium, Vivado, Verilator and the compiler toolchain run separately from the archived source. The toolchain record identifies those used for measured runs. [Local SBOM](SBOM.local.cdx.json) · [Toolchain](baseline/TOOLCHAIN.md)

The hardware checkout, PicoRV32 and CV32E40P remain separate inputs. The source review archive excludes the `evidence/` and `.tooling/` trees. The Git repository does contain `evidence/`, and the MIT license does not cover everything in it:

| In `evidence/` | Origin | Terms |
| --- | --- | --- |
| Weights and logits of the bearing models (`pu3_*`, and `bearing` in the `k4-os-model-fit-*` runs with its 8 features per recording) | trained on the Paderborn University KAt-DataCenter bearing data | CC BY-NC 4.0: attribution, non-commercial use only. [Attribution](coordination/PADERBORN_PERMISSION.md) |
| Weights and logits of the speech models (`kws10_*`, and `speech` in the same runs) | trained on Google Speech Commands v0.02 (Warden, 2018) | CC BY 4.0: attribution |
| Records of the ECG models (`ecg5_*`) | PTB-XL 1.0.3 (Wagner et al., Scientific Data 7, 154, 2020; DOI 10.13026/kfzx-aw45), via PhysioNet | CC BY 4.0: attribution |
| The Fault-V 1.0 demo program and its records (`v1-*`, `k2-boot-*`) | its model used the Case Western Reserve University bearing data | no explicit license from the data owner: research and evaluation use only; no rights are granted here |
| License files, file lists and tool output for PicoRV32 (ISC) and CV32E40P (Solderpad 0.51) in the `k1-external-*` and `k5-external-*` runs | their upstream projects | the `COPYING` and `LICENSE` files beside them |
| Reports and logs of Vivado, Verilator, Yosys and other tools | their owners | the notices in the files |

No dataset is in this repository. The Fault-V 1.0 network runs contain two short INT8 excerpts, resampled and quantized, as test input: about one second of Speech Commands (8,192 samples at 8 kHz) and 64 ms of one Paderborn vibration recording (1,024 samples at 16 kHz). They are under the terms above. There is no ECG signal. The 2.0 network runs use pseudo-random input from fixed seeds. The RTL and firmware copied from the hardware repository are under its MIT license; its [notice](https://github.com/Ian684/fault-v/blob/main/v2/NOTICE.md) lists the exceptions. Benchmark receipts retain upstream commits and checked license files. [External comparisons](acceptance/K5_REPORT.md)

The frozen data share uses Speech Commands for primary evaluation and Paderborn for the secondary domain. CWRU is limited to pilot engineering evidence. The archive scope excludes the dataset and board-data directories. [Data authorities](baseline/PRIMARY_DATA.md) · [Paderborn attribution](coordination/PADERBORN_PERMISSION.md)

Ecosystem source is under the MIT license in LICENSE, matching the owner's hardware repository (ADR 0021). It does not cover the data sets, external cores, toolchains or the hardware checkout, which keep their own terms. The final release dependency review is part of the release bundle that follows full acceptance.
