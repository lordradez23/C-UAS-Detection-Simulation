import numpy as np
import pytest
from scipy.linalg import expm
from scipy.stats import chi2

from cuas.detect import motion
from cuas.detect.motion import HOVER_DENSITY, HOVER_TIME_S, Motion
from cuas.geometry import Array

H = np.eye(6)[:3]


def follow(positions: Array, sigma: float, steady_only: bool = False) -> tuple[Array, Array]:
    """Track noisy positions at 1 Hz. Returns estimates and motion weights at each step."""
    weights = np.array([[1.0, 0, 0]]) if steady_only else motion.INITIAL_WEIGHTS[None]
    mean = np.zeros((1, 3, 6))
    mean[..., :3] = positions[0]
    covariance = np.tile(np.diag([sigma**2] * 3 + [400.0] * 3), (1, 3, 1, 1))
    estimates, history = [], []
    for position in positions[1:]:
        mean, covariance, weights = motion.predict(mean, covariance, weights, 1.0)
        if steady_only:
            weights = np.array([[1.0, 0, 0]])
        s = covariance[..., :3, :3] + sigma**2 * np.eye(3)
        gap = position - mean[..., :3]
        solved = np.linalg.solve(s, gap[..., None])[..., 0]
        likelihood = np.exp(-np.sum(gap * solved, axis=-1) / 2) / np.sqrt(np.linalg.det(s))
        gain = np.swapaxes(np.linalg.solve(s, covariance[..., :3, :]), -1, -2)
        mean = mean + (gain @ gap[..., None])[..., 0]
        covariance = covariance - gain @ covariance[..., :3, :]
        weights = weights * likelihood
        weights = weights / weights.sum()
        estimates.append(motion.combine(mean, covariance, weights)[0][0])
        history.append(weights[0])
    return np.array(estimates), np.array(history)


def path(*legs: tuple[int, tuple[float, float]]) -> Array:
    """Positions once a second along legs of (seconds, velocity)."""
    steps = [velocity for seconds, velocity in legs for _ in range(seconds)]
    ground = np.vstack([[0.0, 0.0], np.cumsum(steps, axis=0)])
    return np.column_stack([ground, np.full(len(ground), 100.0)])


@pytest.mark.req("SRS-TRK-03")
def test_weights_follow_what_the_target_is_doing() -> None:
    truth = path((30, (0, 20)), (3, (18, 5)), (20, (18, 5)), (30, (0, 0)))
    noisy = truth + np.random.default_rng(1).normal(0, 2, truth.shape)
    _, weights = follow(noisy, 2.0)
    assert weights[25].argmax() == Motion.STEADY
    assert weights[30:33, Motion.MANOEUVRE].max() > 0.5
    assert weights[-1].argmax() == Motion.HOVER
    assert weights.sum(axis=1) == pytest.approx(1.0)


@pytest.mark.req("SRS-TRK-03")
def test_three_models_beat_one_in_turns() -> None:
    truth = path((20, (0, 20)), (20, (20, 0)), (20, (0, -20)), (20, (0, 0)))
    rng = np.random.default_rng(2)
    errors = {False: [], True: []}  # type: dict[bool, list[float]]
    for _ in range(20):
        noisy = truth + rng.normal(0, 3, truth.shape)
        for steady_only, found in errors.items():
            estimate, _ = follow(noisy, 3.0, steady_only)
            found.append(float(np.mean((estimate[:, :3] - truth[1:]) ** 2)))
    assert np.mean(errors[False]) < 0.5 * np.mean(errors[True])


def test_hover_model_matches_numerical_integration() -> None:
    """Van Loan's method gives transition and noise from the differential equation itself."""
    dt = 0.7
    a = np.zeros((2, 2))
    a[0, 1], a[1, 1] = 1, -1 / HOVER_TIME_S
    noise = np.diag([0.0, HOVER_DENSITY])
    block = expm(np.block([[-a, noise], [np.zeros((2, 2)), a.T]]) * dt)
    f = block[2:, 2:].T
    q = f @ block[:2, 2:]
    ours_f, ours_q = motion._hover(dt)
    assert ours_f[np.ix_([0, 3], [0, 3])] == pytest.approx(f)
    assert ours_q[np.ix_([0, 3], [0, 3])] == pytest.approx(q)


@pytest.mark.req("SRS-PRF-07")
def test_prediction_uncertainty_is_honest_for_a_target_that_switches_as_assumed() -> None:
    """Simulate exactly the assumed motion; errors must match the stated covariance."""
    rng = np.random.default_rng(7)
    n = 4000
    f, q, switching = motion._models(1.0)
    roots = np.linalg.cholesky(q)
    mode = rng.choice(3, n, p=motion.INITIAL_WEIGHTS)
    state = np.tile([0.0, 0, 100, 5, 10, 0], (n, 1))
    mean = np.tile(state[0], (1, 3, 1))
    covariance = np.tile(np.eye(6) * 1e-9, (1, 3, 1, 1))
    weights = motion.INITIAL_WEIGHTS[None]
    for _ in range(5):
        mode = np.array([rng.choice(3, p=switching[m]) for m in mode])
        state = np.einsum("nij,nj->ni", f[mode], state)
        state += np.einsum("nij,nj->ni", roots[mode], rng.normal(size=(n, 6)))
        mean, covariance, weights = motion.predict(mean, covariance, weights, 1.0)
    centre, total = motion.combine(mean, covariance, weights)
    error = state - centre[0]
    nees = np.einsum("ni,ij,nj->n", error, np.linalg.inv(total[0]), error)
    assert nees.mean() == pytest.approx(6.0, abs=0.35)
    assert chi2.cdf(np.median(nees), 6) < 0.5  # heavier tails than one Gaussian, as expected


def test_two_short_steps_are_close_to_one_long_step() -> None:
    mean = np.tile([0.0, 0, 100, 5, 10, 0], (1, 3, 1))
    covariance = np.tile(np.eye(6), (1, 3, 1, 1))
    weights = motion.INITIAL_WEIGHTS[None]
    once = motion.predict(mean, covariance, weights, 0.2)
    first, spread, share = motion.predict(mean, covariance, weights, 0.1)
    twice = motion.predict(first, spread, share, 0.1)
    assert twice[2] == pytest.approx(once[2])
    a, b = motion.combine(*once), motion.combine(*twice)
    assert a[0] == pytest.approx(b[0], abs=0.02)
    assert a[1] == pytest.approx(b[1], abs=0.05)
