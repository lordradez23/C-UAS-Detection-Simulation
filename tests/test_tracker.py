import math

import numpy as np
import pytest
from scipy.stats import chi2

from cuas.contracts import Plot, SensorKind, SensorSite, Track, TrackStatus
from cuas.detect.ekf import initiate, innovate, predict, transition, update
from cuas.detect.tracker import SingleTargetTracker, TrackerSettings
from cuas.geometry import observe

SENSOR = np.array([0.0, 0.0, 10.0])
SIGMA = np.array([2.0, math.radians(0.3), math.radians(0.5), 0.5])
SITE = SensorSite(sensor_id="r", sensor_kind=SensorKind.RADAR, position=(0, 0, 10))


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


def follow(tracker: SingleTargetTracker, times: range) -> None:
    for time in times:
        tracker.process([plot(time, inbound(time))])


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
    nees = np.zeros((runs, steps))
    for run in range(runs):
        truth = np.array([800.0, 2500.0, 150.0, 0.0, 0.0, 0.0])
        unit = (truth[:3] - SENSOR) / np.linalg.norm(truth[:3] - SENSOR)
        across = rng.normal(0, cross, 3)
        truth[3:] = -15 * unit + across - (across @ unit) * unit
        measured = observe(truth[:3] - SENSOR, truth[3:]) + rng.normal(0, SIGMA)
        estimate = initiate(measured, noise, SENSOR, cross)
        for step in range(steps):
            truth = f @ truth + root @ rng.normal(size=6)
            measured = observe(truth[:3] - SENSOR, truth[3:]) + rng.normal(0, SIGMA)
            estimate = predict(estimate, 1.0, q)
            estimate = update(estimate, innovate(estimate, measured, noise, SENSOR), noise)
            error = truth - estimate.mean
            nees[run, step] = error @ np.linalg.solve(estimate.covariance, error)

    # Runs are independent, so the sum over runs at one time is chi-square distributed.
    low, high = chi2.ppf([0.025, 0.975], 6 * runs) / runs
    average = nees.mean(axis=0)
    assert low <= average[-1] <= high
    assert np.mean((average >= low) & (average <= high)) >= 0.8


@pytest.mark.req("SRS-TRK-01")
def test_track_starts_confirms_and_follows() -> None:
    tracker = SingleTargetTracker([SITE])
    follow(tracker, range(2))
    assert only(tracker.tracks_at(1)).status is TrackStatus.TENTATIVE
    follow(tracker, range(2, 20))
    track = only(tracker.tracks_at(19.5))
    assert track.status is TrackStatus.CONFIRMED
    assert track.state == pytest.approx(inbound(19.5), abs=1.0)


@pytest.mark.req("SRS-TRK-01")
def test_track_is_dropped_after_silence_and_restarts_with_a_new_id() -> None:
    tracker = SingleTargetTracker([SITE])
    follow(tracker, range(5))
    first = only(tracker.tracks_at(9)).track_id
    assert tracker.tracks_at(9.1) == []
    follow(tracker, range(12, 13))
    assert only(tracker.tracks_at(12)).track_id != first


def test_uncertainty_grows_without_measurements() -> None:
    tracker = SingleTargetTracker([SITE])
    follow(tracker, range(10))
    now, later = only(tracker.tracks_at(9)), only(tracker.tracks_at(13))
    assert np.trace(np.array(later.covariance)) > np.trace(np.array(now.covariance))


def test_nearest_plot_is_used_and_distant_ones_ignored() -> None:
    tracker, clean = SingleTargetTracker([SITE]), SingleTargetTracker([SITE])
    follow(tracker, range(10))
    follow(clean, range(11))
    other = (1500.0, 1500.0, 100.0, 0.0, 0.0, 0.0)
    tracker.process([plot(10, other), plot(10, inbound(10))])
    assert tracker.tracks_at(10) == clean.tracks_at(10)
    before = tracker.tracks_at(11)
    tracker.process([plot(11, other)])
    assert tracker.tracks_at(11) == before


def test_late_plots_and_other_sensors_do_not_disturb_the_track() -> None:
    tracker = SingleTargetTracker([SITE])
    follow(tracker, range(10))
    before = tracker.tracks_at(10)
    tracker.process([plot(5, inbound(5), delay=5)])
    bearing = Plot(
        sensor_id="rf",
        sensor_kind=SensorKind.RF,
        measured_at=10,
        arrived_at=10,
        measurement=(1.0,),
        covariance=((0.01,),),
    )
    tracker.process([bearing])
    tracker.process([])
    assert tracker.tracks_at(10) == before


def test_track_crossing_due_south_survives_the_azimuth_wrap() -> None:
    tracker = SingleTargetTracker([SITE], TrackerSettings())
    for time in range(20):
        tracker.process([plot(time, (-200.0 + 20 * time, -1000.0, 100.0, 20.0, 0.0, 0.0))])
    assert only(tracker.tracks_at(19)).track_id == 1
    assert only(tracker.tracks_at(19)).state[0] == pytest.approx(180, abs=2)
