"""Intervals and tests used for every reported comparison (SRS section 7.3).

They cover chance alone: how much a result might move with other random seeds. They say
nothing about errors in the models themselves.
"""

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import numpy as np
from scipy.stats import binomtest, chi2, norm

RESAMPLES = 10_000
_SEED = 20_260  # only so that the same data always give the same interval


@dataclass(frozen=True)
class Estimate:
    value: float
    low: float  # 95% limits
    high: float
    n: int


def wilson(successes: int, n: int) -> Estimate:
    """A proportion."""
    if not 0 <= successes <= n or n == 0:
        raise ValueError("need 0 <= successes <= n and n > 0")
    z = float(norm.ppf(0.975))
    share = successes / n
    centre = (share + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(share * (1 - share) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return Estimate(share, max(centre - half, 0.0), min(centre + half, 1.0), n)


def poisson_rate(count: int, exposure: float) -> Estimate:
    """Events per unit of exposure, with exact limits."""
    low = float(chi2.ppf(0.025, 2 * count)) / 2 if count else 0.0
    high = float(chi2.ppf(0.975, 2 * count + 2)) / 2
    return Estimate(count / exposure, low / exposure, high / exposure, count)


def bootstrap_mean(values: Sequence[float]) -> Estimate:
    """A mean, or a mean paired difference, by resampling runs."""
    data = np.asarray(values, dtype=float)
    if len(data) == 0:
        return Estimate(math.nan, math.nan, math.nan, 0)
    if len(data) == 1:
        return Estimate(float(data[0]), math.nan, math.nan, 1)
    rng = np.random.default_rng(_SEED)
    means = data[rng.integers(0, len(data), (RESAMPLES, len(data)))].mean(axis=1)
    low, high = np.percentile(means, [2.5, 97.5])
    return Estimate(float(data.mean()), float(low), float(high), len(data))


def sign_flip_p(differences: Sequence[float]) -> float:
    """Two-sided p-value for "no difference on average".

    If the two configurations were alike, each paired difference would be as likely to
    have the opposite sign. This counts how often random signs give so large a mean.
    """
    data = np.asarray(differences, dtype=float)
    if len(data) == 0:
        return math.nan
    rng = np.random.default_rng(_SEED)
    signs = rng.choice([-1.0, 1.0], (RESAMPLES, len(data)))
    chance = np.abs(signs @ data) >= abs(data.sum()) - 1e-9
    return float((1 + chance.sum()) / (1 + RESAMPLES))


def mcnemar_p(first_only: int, second_only: int) -> float:
    """Exact two-sided p-value for paired yes-or-no outcomes that disagree."""
    n = first_only + second_only
    return 1.0 if n == 0 else float(binomtest(first_only, n).pvalue)


def holm(p_values: Mapping[str, float]) -> dict[str, float]:
    """Adjusted p-values, so that testing several hypotheses does not favour a lucky one."""
    adjusted, largest = {}, 0.0
    for rank, name in enumerate(sorted(p_values, key=lambda k: p_values[k])):
        largest = max(largest, min(1.0, (len(p_values) - rank) * p_values[name]))
        adjusted[name] = largest
    return adjusted
