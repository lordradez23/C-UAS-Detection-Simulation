import math

import numpy as np
import pytest

from cuas.evaluate.statistics import (
    bootstrap_mean,
    holm,
    mcnemar_p,
    poisson_rate,
    sign_flip_p,
    wilson,
)


def test_wilson_matches_the_planned_precision() -> None:
    found = wilson(347, 385)  # the sample size planned in SRS section 7.3
    assert (found.high - found.low) / 2 == pytest.approx(0.03, abs=0.002)
    assert wilson(0, 10).low == 0 and wilson(10, 10).high == pytest.approx(1)
    with pytest.raises(ValueError, match="successes"):
        wilson(3, 2)


def test_no_events_in_three_hours_is_not_quite_enough() -> None:
    # The two-sided 95% limit needs 3.7 hours; the one-sided one needs 3.0.
    assert poisson_rate(0, 3.0).high == pytest.approx(3.689 / 3, abs=1e-3)
    assert poisson_rate(0, 3.7).high < 1


def test_bootstrap_covers_the_true_mean_about_95_percent_of_the_time() -> None:
    rng = np.random.default_rng(1)
    hits = 0
    for _ in range(200):
        found = bootstrap_mean(rng.normal(3, 2, 40).tolist())
        hits += found.low <= 3 <= found.high
    assert 0.88 <= hits / 200 <= 0.99
    assert math.isnan(bootstrap_mean([]).value)


def test_sign_flips_tell_a_real_difference_from_chance() -> None:
    rng = np.random.default_rng(2)
    assert sign_flip_p(rng.normal(1, 1, 30).tolist()) < 0.01
    chance = [sign_flip_p(rng.normal(0, 1, 12).tolist()) for _ in range(100)]
    assert sum(p < 0.05 for p in chance) <= 12
    assert sign_flip_p([0.0, 0.0]) == 1


def test_mcnemar_uses_only_disagreements() -> None:
    assert mcnemar_p(0, 0) == 1
    assert mcnemar_p(0, 10) == pytest.approx(2 / 1024)


def test_holm_by_hand() -> None:
    found = holm({"a": 0.01, "b": 0.04, "c": 0.03})
    assert found == pytest.approx({"a": 0.03, "c": 0.06, "b": 0.06})
