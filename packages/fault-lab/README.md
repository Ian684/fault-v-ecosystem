# fault-lab

Research tooling is tracked under LAB01–LAB12.

```sh
python -B fv.py lab bench baseline.json candidate.json
python -B fv.py lab ppa --hardware ../Fault_V2_Diamond/fault-v
python -B fv.py lab release-check --target fv1-asic-core --spec PATH_TO_FROZEN_ECOSYSTEM_SPEC
```

`bench` checks boundary, execution context, paired observations and artifact hashes. A pair with too few observations remains `LIMITED`. `ppa` works from the pinned hardware commit and reports historical area, timing, core physical screens and power estimate scope. `release-check` audits the frozen matrix and referenced raw evidence. It currently exits 1 for the blocked v1 software milestone. See [K5 evidence](../../docs/acceptance/K5_REPORT.md).
