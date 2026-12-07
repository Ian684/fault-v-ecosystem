# Third-party components and evidence

The local CycloneDX inventory captures installed FaultCC and FaultDebug Python packages, the three core Python research libraries used for training and audit, and the Playwright package from the browser QA lock. It records declared license metadata where available. Python itself, node, Chromium, Vivado, Verilator and the compiler toolchain run separately from the archived source. The toolchain record identifies those used for measured runs. [Local SBOM](SBOM.local.cdx.json) · [Toolchain](baseline/TOOLCHAIN.md)

The hardware checkout, PicoRV32 and CV32E40P remain separate inputs. The source review archive excludes the `evidence/` and `.tooling/` trees, including captured external HDL, tool installations and experiment bundles. Individual benchmark receipts retain upstream commits and checked local license files. [External comparisons](acceptance/K5_REPORT.md)

The frozen data share uses Speech Commands for primary evaluation and Paderborn for the secondary domain. CWRU is limited to pilot engineering evidence. The archive scope excludes the dataset and board-data directories. [Data authorities](baseline/PRIMARY_DATA.md) · [Paderborn attribution](coordination/PADERBORN_PERMISSION.md)

The ecosystem publication license and the final release dependency and license review require the owner's approval. This source archive serves local review.
