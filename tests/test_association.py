from datetime import datetime, timedelta
from itertools import product

import numpy as np
import pytest
from stonesoup.dataassociator.probability import JPDA
from stonesoup.hypothesiser.probability import PDAHypothesiser
from stonesoup.models.measurement.linear import LinearGaussian
from stonesoup.models.transition.linear import (
    CombinedLinearGaussianTransitionModel,
    ConstantVelocity,
)
from stonesoup.predictor.kalman import KalmanPredictor
from stonesoup.types.detection import Detection
from stonesoup.types.state import GaussianState
from stonesoup.types.track import Track as StoneTrack
from stonesoup.updater.kalman import KalmanUpdater

from cuas.detect.association import joint_probabilities, nearest_probabilities
from cuas.detect.ekf import transition
from cuas.geometry import Array


def by_enumeration(ratios: Array) -> Array:
    """Exact answer: add up every allowed set of pairings."""
    tracks, plots = ratios.shape
    total, share = 0.0, np.zeros_like(ratios)
    for choice in product(range(-1, plots), repeat=tracks):
        used = [plot for plot in choice if plot >= 0]
        if len(used) != len(set(used)):
            continue
        weight = float(np.prod([ratios[i, j] for i, j in enumerate(choice) if j >= 0]))
        total += weight
        for i, j in enumerate(choice):
            if j >= 0:
                share[i, j] += weight
    return share / total


@pytest.mark.req("SRS-TRK-02")
def test_uncontested_plots_match_the_exact_answer() -> None:
    ratios = np.array([[3.0, 0.5, 0.0], [0.0, 0.0, 9.0]])
    assert joint_probabilities(ratios) == pytest.approx(by_enumeration(ratios), abs=1e-6)
    assert joint_probabilities(np.array([[4.0]])) == pytest.approx(0.8)


@pytest.mark.req("SRS-TRK-02")
def test_contested_plots_are_close_to_the_exact_answer() -> None:
    rng = np.random.default_rng(3)
    errors = []
    for _ in range(200):
        ratios = 10 ** rng.uniform(-2, 3, (3, 4)) * (rng.random((3, 4)) < 0.7)
        errors.append(np.max(np.abs(joint_probabilities(ratios) - by_enumeration(ratios))))
    assert np.mean(errors) < 0.03
    assert np.max(errors) < 0.2


def test_joint_probabilities_never_use_a_plot_or_track_twice() -> None:
    rng = np.random.default_rng(4)
    p = joint_probabilities(10 ** rng.uniform(-3, 6, (30, 40)))
    assert np.all(p >= 0)
    assert np.all(p.sum(axis=0) <= 1 + 1e-4)
    assert np.all(p.sum(axis=1) <= 1)


@pytest.mark.req("SRS-TRK-02")
def test_nearest_commits_to_the_best_overall_pairing() -> None:
    # Track 0 slightly prefers plot 0, but track 1 can only use plot 0.
    ratios = np.array([[50.0, 40.0], [30.0, 0.0]])
    assert nearest_probabilities(ratios).tolist() == [[0, 1], [1, 0]]
    assert nearest_probabilities(np.array([[0.5]])).tolist() == [[0]]


@pytest.mark.parametrize("associate", [joint_probabilities, nearest_probabilities])
def test_nothing_to_associate(associate) -> None:  # type: ignore[no-untyped-def]
    assert associate(np.zeros((2, 0))).shape == (2, 0)
    assert associate(np.zeros((0, 3))).shape == (0, 3)


@pytest.mark.req("SRS-TRK-02")
def test_agrees_with_stone_soup_on_a_linear_case() -> None:
    """Two tracks 12 m apart share three plots. Prediction and JPDA against Stone Soup."""
    start = datetime(2026, 1, 1)
    q, pd, density, variance = 0.5, 0.8, 1e-3, 9.0
    states = np.array([[0.0, 5.0, 0.0, 0.0], [12.0, 5.0, 0.0, 0.0]])  # x, vx, y, vy
    covariance = np.diag([25.0, 1.0, 25.0, 1.0])
    plots = np.array([[4.0, 1.0], [13.0, -2.0], [30.0, 5.0]])

    model = LinearGaussian(4, (0, 2), np.diag([variance, variance]))
    motion = CombinedLinearGaussianTransitionModel([ConstantVelocity(q), ConstantVelocity(q)])
    predictor = KalmanPredictor(motion)
    hypothesiser = PDAHypothesiser(
        predictor, KalmanUpdater(None), density, prob_detect=pd, prob_gate=1 - 1e-12
    )
    tracks = [StoneTrack([GaussianState(s, covariance, timestamp=start)]) for s in states]
    now = start + timedelta(seconds=1)
    detections = [Detection(p, timestamp=now, measurement_model=model) for p in plots]
    result = JPDA(hypothesiser).associate(tracks, set(detections), now)
    theirs = np.zeros((2, 3))
    for i, track in enumerate(tracks):
        for hypothesis in result[track]:
            if hypothesis:
                j = next(k for k, d in enumerate(detections) if d is hypothesis.measurement)
                theirs[i, j] = float(hypothesis.probability)

    # The same case with this project's prediction, in its state order x, y, z, vx, vy, vz.
    f, noise = transition(1.0, q)
    order = [0, 3, 1, 4]
    f, noise = f[np.ix_(order, order)], noise[np.ix_(order, order)]
    h = np.array([[1.0, 0, 0, 0], [0, 0, 1.0, 0]])
    spread = h @ (f @ covariance @ f.T + noise) @ h.T + variance * np.eye(2)
    gap = plots[None] - (states @ f.T @ h.T)[:, None]
    distance = np.einsum("ijk,kl,ijl->ij", gap, np.linalg.inv(spread), gap)
    likelihood = np.exp(-distance / 2) / np.sqrt(np.linalg.det(2 * np.pi * spread))
    ratios = pd * likelihood / density / (1 - pd)

    assert by_enumeration(ratios) == pytest.approx(theirs, abs=1e-6)
    assert joint_probabilities(ratios) == pytest.approx(theirs, abs=0.03)
