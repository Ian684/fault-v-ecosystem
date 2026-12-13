# ADR 0030 — Scoped v1 ASIC retirement timing

O01 proposes PASS pending Claude verification. Freeze the five successful 2026-12-07 K3 v1 compiler runs with archived kernel_cycles, identified by exact package SHA-256 in [the receipt](../../evidence/o01-compare-20261213-02/receipt.json). Hardware is fv1-asic-core at 78ac5dafed39086dcfbdd36641ed08dff7d4b1d8. Use default IMEM and DMEM delays of one, no competing masters and a single idle UART transmit. The target-wide cycle_model capability stays false. The functional default, architectural trace and ABI stay unchanged.

Count active edges from first accepted IMEM request through each retirement inclusive. Exclude loading, reset, terminal EBREAK and UART drain. GPIO intervals run from an output transition to 1 through the transition to 2 by subtraction. Each GPIO write takes effect one clock before retirement, so this offset cancels.

## Rules derived from the pinned final/design/rtl sources

control_fsm.sv serializes instructions. fault_v_memory.sv consumes request, delay and response clocks for fetch, followed by decode. ALU, jump and either branch outcome add two clocks for six total. FENCE costs five. Address and check precede SRAM request, delay and response for nine per store and ten per load including writeback. fault_v_io.sv uses a registered response, saving one cycle for GPIO and idle TX. fault_v_soc.sv routes program_status through u_dmem WITH_STATUS. custom_exec.sv adds start, execution, response and commit for eight total including DOT4 and MUL16. DOT4ACC and MAC16 read old rd, while DOT8 and RQNT8 take a second execution step, for nine. Standard MUL and DIV are illegal on v1.

Outside these hashes, supported runs are estimated. Reject job MMIO, GPIO input, UART polling and repeated TX. Scenario A exercises DMA. WordBus completes jobs on a status read and cannot predict the RTL arbitration schedule. No timing claim covers other packages, arbitrary wait states, v2 or boards.

## Independent comparison

The [XSim run](../../evidence/o01-xsim-20261213-01/receipt.json) reuses each archived packet, two boots and tb_soc_dma with TRACE_PROFILE. The wrapper records the first accepted fetch. Compare every RETIRE timestamp relative to that edge and compare both boots' GPIO differences with the archived XSim stdout and kernel_cycles. Only identity hashes affect the CLI label. No RTL timing feeds the predictor.

| K3 suffix | Cycles per boot, model and RTL | GPIO intervals per boot | Maximum absolute error |
|---|---:|---|---:|
| 123835Z-2d8ac8ae | 10428 | 4695, 4701 | 0 |
| 123835Z-2ea98f4c | 10428 | 4695, 4701 | 0 |
| 125443Z-2580e588 | 10402 | 4682, 4688 | 0 |
| 125443Z-42f6843b | 10428 | 4695, 4701 | 0 |
| 131012Z-5097b9e7 | 34205 | 9883, 11239, 10099 | 0 |

The [first comparison](../../evidence/o01-compare-20261213-01/comparison.csv) undercounted the last store by one clock on every boot by treating program_status as IO. After correcting the routing rule, [all 23,150 retirement edges and 22 intervals](../../evidence/o01-compare-20261213-02/comparison.csv) matched. No package was removed.

Reproduce with unused evidence directory names and the specified Python environment on Windows with Vivado 2022.2.

```
python -B tests/o01_rtl.py o01-xsim-review-01
python -B tests/o01_compare.py o01-xsim-review-01 o01-compare-review-01
```
