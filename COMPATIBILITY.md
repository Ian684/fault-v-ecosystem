# Target compatibility

| Module | fv1-asic-core | fv1-fpga-demo | Fault-V 2.0 |
| --- | --- | --- | --- |
| FaultSim | SIM_ONLY for CPU and the v1 UART/C/DMA slice | SIM_ONLY for the directed CPU smoke | BLOCKED |
| FaultSDK | SIM_ONLY for the register-only and UART/C/DMA examples | UNSUPPORTED for arbitrary firmware on the existing image | BLOCKED |
| FaultNN | NOT_RUN | NOT_RUN | BLOCKED |
| FaultCC | NOT_RUN | NOT_RUN | BLOCKED |
| FaultOS | NOT_RUN | NOT_RUN | BLOCKED |
| FaultDebug | NOT_RUN | NOT_RUN | BLOCKED |
| FaultLab | H0/H1 historical package identity verified | Build artifact identity verified | BLOCKED |
| FaultStudio | NOT_RUN | NOT_RUN | BLOCKED |

The 2.0 column depends on an owner-approved target contract. The former FPGA CNN evidence describes the fixed overlay and four built-in cases. This session tested two source-level CPU RTL implementations with the same directed program. It did not operate an FPGA board or an ASIC.
