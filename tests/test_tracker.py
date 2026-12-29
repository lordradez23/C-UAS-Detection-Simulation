import math

import numpy as np
import pytest
from scipy.stats import chi2

from cuas.contracts import Plot, SensorKind, SensorSite, Track, TrackStatus
from cuas.detect.ekf import Estimate, initiate, innovate, predict, transition, update
from cuas.detect.tracker import NearestNeighbourTracker, TrackerSettings
from cuas.geometry import Array, observe

SENSOR = np.array([0.0, 0.0, 10.0])
SIGMA = np.array([2.0, math.radians(0.3), math.radians(0.5), 0.5])
SITE = SensorSite(
    sensor_id="r", sensor_kind=SensorKind.RADAR, position=(0, 0, 10), coverage_m=5000, period_s=1
)


def plot(time: float, state: tuple[float, ...], delay: float = 0.0) -> Plot:
    measured = observe(np.array(state[:3]) - SENSOR, np.array(state[3:], float))
    return Plot(
        sensor_id="r",
        sensor_kind=SensorKind.RADAR,
        measured_at=time,
        arrived_at=time + delay,
        measurement=tuple(measured.tolist()),
        covariance=tuple(tuple(row) for row in np.diag(SIGMA**2).tolist()),
    )


def inbound(time: float) -> tuple[float, ...]:
    return (0.0, 3000.0 - 20 * time, 100.0, 0.0, -20.0, 0.0)


def follow(tracker: NearestNeighbourTracker, times: range) -> None:
    for time in times:
        tracker.process("r", time, [plot(time, inbound(time))])


def only(tracks: list[Track]) -> Track:
    (track,) = tracks
    return track


@pytest.mark.req("SRS-PRF-07")
def test_filter_uncertainty_is_honest_when_models_match() -> None:
    """Averaged normalised squared error must be what the filter's covariance predicts."""
    rng = np.random.default_rng(20)
    runs, steps, q, cross = 300, 40, 1.0, 20.0
    noise = np.diag(SIGMA**2)
    f, process = transition(1.0, q)
    root = np.linalg.cholesky(process)
    position = np.array([800.0, 2500.0, 150.0]) - SENSOR
    unit = position / np.linalg.norm(position)
    across = rng.normal(0, cross, (runs, 3))
    velocity = -15 * unit + across - (across @ unit)[:, None] * unit
    truth = np.hstack([np.tile(SENSOR + position, (runs, 1)), velocity])

    def measure() -> Array:
        return observe(truth[:, :3] - SENSOR, truth[:, 3:]) + rng.normal(0, SIGMA, (runs, 4))

    first = [initiate(z, noise, SENSOR, cross) for z in measure()]
    estimate = Estimate(np.array([e.mean for e in first]), np.array([e.covariance for e in first]))
    nees = np.zeros((runs, steps))
    for step in range(steps):
        truth = truth @ f.T + rng.normal(size=(runs, 6)) @ root.T
        estimate = predict(estimate, 1.0, q)
        estimate = update(estimate, innovate(estimate, measure(), noise, SENSOR), noise)
        error = truth - estimate.mean
        solved = np.linalg.solve(estimate.covariance, error[..., None])[..., 0]
        nees[:, step] = np.sum(error * solved, axis=1)

    # Runs are independent, so the sum over runs at one time is chi-square distributed.
    low, high = chi2.ppf([0.025, 0.975], 6 * runs) / runs
    average = nees.mean(axis=0)
    assert low <= average[-1] <= high
    assert np.mean((average >= low) & (average <= high)) >= 0.8


@pytest.mark.req("SRS-TRK-01")
def test_track_is_confirmed_on_the_fourth_hit() -> None:
    tracker = NearestNeighbourTracker([SITE])
    follow(tracker, range(3))
    assert tracker.tracks_at(2) == []
    follow(tracker, range(3, 20))
    track = only(tracker.tracks_at(19.5))
    assert track.status is TrackStatus.CONFIRMED
    assert track.state == pytest.approx(inbound(19.5), abs=1.0)


@pytest.mark.req("SRS-TRK-01")
@pytest.mark.parametrize(
    ("hits", "confirmed"), [("11011", True), ("10111", True), ("11001", False), ("100111", False)]
)
def test_confirmation_needs_four_hits_in_five_scans(hits: str, confirmed: bool) -> None:
    tracker = NearestNeighbourTracker([SITE])
    for time, hit in enumerate(hits):
        tracker.process("r", time, [plot(time, inbound(time))] if hit == "1" else [])
    assert bool(tracker.tracks_at(len(hits) - 1)) is confirmed


@pytest.mark.req("SRS-TRK-01")
def test_track_is_dropped_after_silence_and_restarts_with_a_new_id() -> None:
    tracker = NearestNeighbourTracker([SITE])
    follow(tracker, range(5))
    first = only(tracker.tracks_at(9)).track_id
    assert tracker.tracks_at(9.1) == []
    follow(tracker, range(12, 16))
    assert only(tracker.tracks_at(15)).track_id != first


def test_uncertainty_grows_without_measurements() -> None:
    tracker = NearestNeighbourTracker([SITE])
    follow(tracker, range(10))
    now, later = only(tracker.tracks_at(9)), only(tracker.tracks_at(13))
    assert np.trace(np.array(later.covariance)) > np.trace(np.array(now.covariance))


@pytest.mark.req("SRS-TRK-01", "SRS-TRK-02")
def test_two_targets_keep_separate_tracks_whatever_the_plot_order() -> None:
    def second(time: float) -> tuple[float, ...]:
        return (150.0, 3000.0 - 20 * time, 100.0, 0.0, -20.0, 0.0)

    tracker = NearestNeighbourTracker([SITE])
    for time in range(15):
        plots = [plot(time, inbound(time)), plot(time, second(time))]
        tracker.process("r", time, plots[:: 1 if time % 2 else -1])
    by_id = {t.track_id: t for t in tracker.tracks_at(14)}
    assert sorted(by_id) == [1, 2]
    east = sorted(t.state[0] for t in by_id.values())
    assert east == pytest.approx([0, 150], abs=2)


@pytest.mark.req("SRS-TRK-02")
def test_scattered_false_alarms_never_confirm_or_displace_the_track() -> None:
    rng = np.random.default_rng(5)
    tracker = NearestNeighbourTracker([SITE])
    for time in range(60):
        false = [
            plot(
                time,
                (*rng.uniform(-4000, 4000, 2), rng.uniform(20, 500), *rng.uniform(-40, 40, 3)),
            )
            for _ in range(28)
        ]
        tracker.process("r", time, [*false, plot(time, inbound(time))])
    assert only(tracker.tracks_at(59)).state == pytest.approx(inbound(59), abs=2)


def test_late_scans_do_not_disturb_the_track() -> None:
    tracker = NearestNeighbourTracker([SITE])
    follow(tracker, range(10))
    before = tracker.tracks_at(10)
    tracker.process("r", 5, [plot(5, inbound(5), delay=5)])
    assert tracker.tracks_at(10) == before


def test_track_crossing_due_south_survives_the_azimuth_wrap() -> None:
    tracker = NearestNeighbourTracker([SITE], TrackerSettings())
    for time in range(20):
        state = (-200.0 + 20 * time, -1000.0, 100.0, 20.0, 0.0, 0.0)
        tracker.process("r", time, [plot(time, state)])
    track = only(tracker.tracks_at(19))
    assert track.track_id == 1
    assert track.state[0] == pytest.approx(180, abs=2)
