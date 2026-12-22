# fault-lab

Research tooling is tracked under LAB01–LAB12.

```sh
python -B fv.py lab bench baseline.json candidate.json
python -B fv.py lab ppa --hardware ../Fault_V2_Diamond/fault-v
python -B fv.py lab release-check --target fv1-asic-core --spec PATH_TO_FROZEN_ECOSYSTEM_SPEC
python -B fv.py lab evidence verify
python -B fv.py lab sweep --manifest docs/baseline/picorv32-sweep.json
python -B fv.py lab sweep --manifest docs/baseline/picorv32-sweep.json --run --vivado D:/Xilinx/Vivado/2022.2/bin
```

`bench` checks boundary, execution context, paired observations and artifact hashes. A pair with too few observations remains `LIMITED`. `ppa` works from the pinned hardware commit and reports historical area, timing, core physical screens and power estimate scope. `release-check` audits the frozen matrix and referenced raw evidence; `--explain` adds what each blocker needs and who it waits for, read from the `Waiting on:` text of the row. It currently exits 1 for the blocked v1 software milestone. See [K5 evidence](../../docs/acceptance/K5_REPORT.md).

`sweep` defaults to a tool-free plan. The explicit Vivado executor produces core-only synthesis receipts and a Pareto frontier from LUT count and setup slack. It uses an isolated backend workspace and caches successful outputs after evidence verification. [Design and limits](../../docs/adr/0016-scoped-fpga-design-exploration.md)

## Paired reporting

The CLI preserves failed and timed-out counts and calculates medians, inclusive IQR and p95 over matched successful pairs. An interval requires at least three warmups per side, 30 intact pairs, a shared `analysis_plan` (relative path, SHA-256, seed and declared order), and matching `recording_id`, `execution_index` and `execution_order` on both sides. The interval uses 2,000 paired recording-block draws and the 2.5th and 97.5th percentiles of their median baseline-to-candidate ratios. The digest binds the saved plan bytes. The acquisition record must establish when the plan was registered and how the order was executed.

## Test-split reference

`int8_reference.py` implements the frozen causal Conv1D numeric contract (RQNT8, per-layer zero history, flat and frame-sum heads, lowest-index ties) and a float forward pass in batched numpy. `tests/run_lab_test_reference.py` uses it to rerun the four frozen models over both sealed test splits and compare every published metric. See [K2 report](../../docs/acceptance/K2_REPORT.md).
