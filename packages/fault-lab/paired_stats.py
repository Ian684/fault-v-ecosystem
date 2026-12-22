"""Paired unit statistics shared by the ecosystem's own benchmark audits (G10, G10b, LAB04).

Written from ADR-0024 §6, not copied from the hardware analyze.py. Hardware results are compared with these numbers;
these functions are never compared with themselves. tests/test_paired_stats.py recomputes the archived receipts.
"""
import statistics

WARMUP = 3
DRAWS, SEED = 2000, 20261203


def unit_median(values, warmup=WARMUP):
    """Median of one unit's values after its warm-up hops."""
    warm = list(values)[warmup:]
    if not warm:
        raise ValueError("no warm values")
    return statistics.median(warm)


def bootstrap(ratios, draws=DRAWS, seed=SEED):
    """95% CI of the median ratio: whole-unit draws from a fresh generator, interpolated 2.5/97.5 percentiles of the
    draw medians. The draws depend on the order of the ratios, so pass them in the registered unit order."""
    import numpy as np
    sample = np.random.default_rng(seed).choice(np.asarray(ratios, dtype=float), size=(draws, len(ratios)))
    return [float(x) for x in np.quantile(np.median(sample, axis=1), [0.025, 0.975])]
