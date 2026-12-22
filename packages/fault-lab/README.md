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

`bench` checks boundary, execution context, paired observations and artifact hashes. A pair with too few observations remains `LIMITED`. `ppa` works from the pinned hardware commit and reports historical area, timing, core physical screens and power estimate scope. `release-check` audits the frozen matrix and referenced raw evidence; `--explain` adds what each blocker needs and who it waits for, read from the `Waiting on:` text of the row. It exits 1 while a required row is open. It reads about 10,000 small evidence files: a few seconds, or up to a minute the first time after a restart. See [K5 evidence](../../docs/acceptance/K5_REPORT.md).

`sweep` defaults to a tool-free plan. The explicit Vivado executor produces core-only synthesis receipts and a Pareto frontier from LUT count and setup slack. It uses an isolated backend workspace and caches successful outputs after evidence verification. [Design and limits](../../docs/adr/0016-scoped-fpga-design-exploration.md)

## Paired reporting

The CLI preserves failed and timed-out counts and calculates medians, inclusive IQR and p95 over matched successful pairs. An interval requires at least three warmups per side, 30 intact pairs, a shared `analysis_plan` (relative path, SHA-256, seed and declared order), and matching `recording_id`, `execution_index` and `execution_order` on both sides. The interval uses 2,000 paired recording-block draws and the 2.5th and 97.5th percentiles of their median baseline-to-candidate ratios. The digest binds the saved plan bytes. The acquisition record must establish when the plan was registered and how the order was executed.

## Test-split reference

`int8_reference.py` implements the frozen causal Conv1D numeric contract (RQNT8, per-layer zero history, flat and frame-sum heads, lowest-index ties) and a float forward pass in batched numpy. `tests/run_lab_test_reference.py` uses it to rerun the four frozen models over both sealed test splits and compare every published metric. See [K2 report](../../docs/acceptance/K2_REPORT.md).

## One-off audits

These scripts are not part of the CLI. Each one checked a fixed hardware commit, dataset or run and wrote the receipt that the acceptance ledger or a report cites. They are kept so that the receipt can be reproduced.

- Data and freezes: `data_intake`, `paderborn_intake`, `paderborn_content`, `audit_paderborn_split`, `audit_data_handoff`, `verify_speech_freeze`, `verify_paderborn_freeze`, `audit_speech_test`, `audit_paderborn_test`
- Models: `run_flat_qat`, `score_flat_tune` (both blocked from the held-out audio by `speech_tune_guard`), `audit_frozen_requantization`, `build_runtime_models`
- Hardware records: `audit_b3`, `audit_b4`, `audit_g2_formal`, `audit_g2_profile`, `audit_g3_dense_match`, `audit_g3_rvfi`, `audit_h2_markers`
