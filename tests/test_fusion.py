import math
from collections.abc import Callable, Iterator
from typing import Any

import numpy as np
import pytest
from scipy.stats import chi2

from cuas.contracts import Plot, SensorHealth, SensorKind, SensorSite, SensorStatus, Track
from cuas.detect import motion
from cuas.detect.ekf import transition
from cuas.detect.fusion import Association, FusionSettings, FusionTracker, RfSilence
from cuas.geometry import observe
from cuas.terrain import Building, Terrain

State = tuple[float, float, float, float, float, float]

SITES = {
    SensorKind.RADAR: SensorSite(
        sensor_id="radar",
        sensor_kind=SensorKind.RADAR,
        position=(0, 0, 10),
        coverage_m=5000,
        period_s=1,
    ),
    SensorKind.RF: SensorSite(
        sensor_id="rf", sensor_kind=SensorKind.RF, position=(0, 0, 10), coverage_m=5000, period_s=1
    ),
}
SIGMA = {
    SensorKind.RADAR: np.array([2.0, math.radians(0.3), math.radians(0.5), 0.5]),
    SensorKind.RF: np.array([math.radians(1.5)]),
}


def status(kind: SensorKind, time: float, health: SensorHealth = SensorHealth.OK) -> SensorStatus:
    return SensorStatus(
        sensor_id=SITES[kind].sensor_id,
        sensor_kind=kind,
        measured_at=time,
        arrived_at=time,
        health=health,
        coverage_m=5000,
    )


def plot(kind: SensorKind, time: float, state: State) -> Plot:
    seen = observe(np.array(state[:3]) - [0, 0, 10], np.array(state[3:]))
    values = seen if kind is SensorKind.RADAR else seen[1:2]
    return Plot(
        sensor_id=SITES[kind].sensor_id,
        sensor_kind=kind,
        measured_at=time,
        arrived_at=time,
        measurement=tuple(values.tolist()),
        covariance=tuple(tuple(row) for row in np.diag(SIGMA[kind] ** 2).tolist()),
    )


def inbound(time: float) -> State:
    return (300.0, 3000.0 - 20 * time, 100.0, 0.0, -20.0, 0.0)


def tracker(terrain: Terrain | None = None, **settings: Any) -> FusionTracker:
    return FusionTracker(list(SITES.values()), FusionSettings(**settings), terrain)


def feed(
    fusion: FusionTracker,
    times: range,
    *,
    path: Callable[[float], State] = inbound,
    radar: bool = True,
    rf: bool = True,
) -> None:
    """One report from each sensor per second, with or without a detection."""
    for time in times:
        for kind, heard in ((SensorKind.RADAR, radar), (SensorKind.RF, rf)):
            fusion.receive(status(kind, time), [plot(kind, time, path(time))] if heard else [])
        fusion.advance(time + 0.5)


def only(tracks: list[Track]) -> Track:
    (track,) = tracks
    return track


def values(track: Track) -> tuple[float, float]:
    assert track.existence is not None
    assert track.emission is not None
    return track.existence, track.emission


@pytest.mark.req("SRS-TRK-01", "SRS-TRK-04")
def test_radar_and_rf_make_one_accurate_track() -> None:
    fusion = tracker()
    feed(fusion, range(3))
    assert fusion.tracks_at(2.5) == []
    feed(fusion, range(3, 20))
    track = only(fusion.tracks_at(19.5))
    assert track.state == pytest.approx(inbound(19.5), abs=1.5)
    assert set(track.sensor_ids) == {"radar", "rf"}
    assert values(track) == pytest.approx((1, 1), abs=0.01)


@pytest.mark.req("SRS-TRK-01")
def test_bearings_alone_never_start_a_track() -> None:
    fusion = tracker()
    feed(fusion, range(30), radar=False)
    assert fusion.tracks_at(29.5) == []


@pytest.mark.req("SRS-TRK-04")
def test_reports_are_used_in_the_order_measured_whatever_order_they_arrive() -> None:
    tidy, shuffled = tracker(), tracker()
    feed(tidy, range(12))
    for time in range(12):
        for kind in (SensorKind.RF, SensorKind.RADAR):
            shuffled.receive(status(kind, time), [plot(kind, time, inbound(time))])
        if time % 2:  # Two seconds' reports are waiting, the RF ones first.
            shuffled.advance(time + 0.5)
    assert shuffled.tracks_at(11.5) == tidy.tracks_at(11.5)
    assert shuffled.late_reports == 0


@pytest.mark.req("SRS-TRK-04")
def test_report_later_than_the_buffer_is_counted_and_ignored() -> None:
    fusion = tracker()
    feed(fusion, range(10))
    before = fusion.tracks_at(10)
    fusion.receive(status(SensorKind.RADAR, 5), [plot(SensorKind.RADAR, 5, inbound(5))])
    fusion.advance(9.6)
    assert fusion.tracks_at(10) == before
    assert fusion.late_reports == 1


@pytest.mark.req("SRS-TRK-06")
def test_silence_follows_the_equations_in_the_srs() -> None:
    """One RF miss, against appendix A.6 worked independently."""
    for silence in RfSilence:
        fusion = tracker(rf_silence=silence)
        feed(fusion, range(10))
        fusion._move_to(10.0)
        r, e = float(fusion._tracks.existence[0]), float(fusion._tracks.emission[0])
        distance = math.dist(inbound(10)[:3], (0, 0, 10))
        snr = 20 + 6 - 20 * math.log10(4 * math.pi * distance * 2.44e9 / 299792458) + 97.98
        pd = min(0.5 * (1 + math.erf((snr - 6) / 4 / math.sqrt(2))), 0.95)
        fusion._use(status(SensorKind.RF, 10), ())
        after = float(fusion._tracks.existence[0]), float(fusion._tracks.emission[0])
        if silence is RfSilence.EMISSION:
            expected = r * (1 - e * pd) / (1 - r * e * pd), e * (1 - pd) / (1 - e * pd)
        elif silence is RfSilence.ABSENCE:
            expected = r * (1 - pd) / (1 - r * pd), e
        else:
            expected = r, e
        assert after == pytest.approx(expected, abs=2e-3)


@pytest.mark.req("SRS-TRK-06")
def test_drone_that_goes_silent_is_kept_and_known_to_be_silent() -> None:
    fusion = tracker()
    feed(fusion, range(10))
    feed(fusion, range(10, 25), rf=False)
    existence, emission = values(only(fusion.tracks_at(24.5)))
    assert existence > 0.95
    assert emission < 0.05
    feed(fusion, range(25, 30))
    assert values(only(fusion.tracks_at(29.5)))[1] > 0.95


@pytest.mark.req("SRS-TRK-06")
def test_only_conventional_fusion_drops_a_silent_drone_in_a_radar_gap() -> None:
    kept = {}
    for silence in RfSilence:
        fusion = tracker(rf_silence=silence)
        feed(fusion, range(10))
        feed(fusion, range(10, 20), rf=False)
        feed(fusion, range(20, 21), rf=False, radar=False)
        kept[silence] = len(fusion.tracks_at(20.5)) == 1
    assert kept == {RfSilence.EMISSION: True, RfSilence.ABSENCE: False, RfSilence.IGNORED: True}


def stops(time: float) -> State:
    """Flies in at 15 m/s and stops dead at 15 s."""
    moving = min(time, 15.0)
    return (0.0, 2000.0 - 15 * moving, 100.0, 0.0, -15.0 if time < 15 else 0.0, 0.0)


@pytest.mark.req("SRS-TRK-03", "SRS-TRK-05")
def test_drone_that_stops_is_kept_because_radar_should_not_see_it() -> None:
    fusion = tracker()
    feed(fusion, range(15), path=stops)
    feed(fusion, range(15, 40), path=stops, radar=False)
    track = only(fusion.tracks_at(39.5))
    assert math.dist(track.state[:3], stops(40)[:3]) < 40
    assert math.hypot(*track.state[3:]) < 2
    assert track.sensor_ids == ("rf",)


def escapes(time: float) -> State:
    """Doubles back so sharply at 15 s that its track cannot follow."""
    if time < 15:
        return (0.0, 2000.0 - 15 * time, 100.0, 0.0, -15.0, 0.0)
    return (0.0, 1800.0 + 15 * (time - 15), 100.0, 0.0, 15.0, 0.0)


@pytest.mark.parametrize("succession", [True, False])
@pytest.mark.req("SRS-TRK-01", "SRS-TRK-03")
def test_drone_that_escapes_its_track_leaves_no_phantom_behind(succession: bool) -> None:
    fusion = tracker(succession=succession)
    feed(fusion, range(15), path=escapes)
    number = only(fusion.tracks_at(14.5)).track_id
    feed(fusion, range(15, 40), path=escapes)
    tracks = fusion.tracks_at(39.5)
    if not succession:  # the old track "hovers" where the drone turned, kept by its radio
        assert len(tracks) == 2
        return
    track = only(tracks)
    assert track.track_id == number
    assert track.emission is not None and track.emission > 0.9
    assert math.dist(track.state[:3], escapes(39.5)[:3]) < 20


@pytest.mark.req("SRS-TRK-01", "SRS-TRK-05")
def test_drone_passing_a_hovering_one_does_not_replace_it() -> None:
    fusion = tracker()
    feed(fusion, range(15), path=stops)
    feed(fusion, range(15, 35), path=stops, radar=False)
    hovering = only(fusion.tracks_at(34.5)).track_id

    def passes(time: float) -> State:
        return (0.0, 2200.0 - 15 * (time - 35), 160.0, 0.0, -15.0, 0.0)

    for time in range(35, 45):
        fusion.receive(status(SensorKind.RADAR, time), [plot(SensorKind.RADAR, time, passes(time))])
        both = [plot(SensorKind.RF, time, path(time)) for path in (stops, passes)]
        fusion.receive(status(SensorKind.RF, time), both)
        fusion.advance(time + 0.5)
    tracks = fusion.tracks_at(44.5)
    assert len(tracks) == 2
    assert hovering in {t.track_id for t in tracks if math.dist(t.state[:3], stops(45)[:3]) < 60}


@pytest.mark.req("SRS-TRK-01")
def test_drone_that_vanishes_is_dropped() -> None:
    fusion = tracker()
    feed(fusion, range(15))
    feed(fusion, range(15, 35), radar=False, rf=False)
    assert fusion.tracks_at(34.5) == []
    assert len(fusion._tracks) == 0


@pytest.mark.req("SRS-TRK-05")
def test_drone_behind_a_known_building_is_expected_to_be_unseen() -> None:
    wall = Terrain(buildings=(Building(centre=(300, 1500), size=(600, 20), height_m=300),))
    kept = []
    for terrain in (None, wall):
        fusion = tracker(terrain)
        feed(fusion, range(10))
        feed(fusion, range(10, 18), radar=False, rf=False)
        kept.append(len(fusion.tracks_at(17.5)))
    assert kept == [0, 1]


@pytest.mark.req("SRS-TRK-07")
def test_failed_sensor_is_not_evidence_and_is_reported() -> None:
    fusion = tracker()
    feed(fusion, range(10))
    assert fusion.coverage_at(9.5).lost == ()
    for time in range(10, 20):
        fusion.receive(status(SensorKind.RADAR, time, SensorHealth.FAILED), [])
        fusion.receive(status(SensorKind.RF, time), [plot(SensorKind.RF, time, inbound(time))])
        fusion.advance(time + 0.5)
    assert only(fusion.tracks_at(19.5)).sensor_ids == ("rf",)
    coverage = fusion.coverage_at(19.5)
    assert (coverage.working, coverage.lost) == (("rf",), ("radar",))
    assert coverage.detection_range_m == 0  # Bearings alone cannot start a track.


@pytest.mark.req("SRS-TRK-01", "SRS-TRK-02")
@pytest.mark.parametrize("association", list(Association))
def test_two_targets_keep_separate_tracks_among_false_alarms(association: Association) -> None:
    rng = np.random.default_rng(5)
    fusion = tracker(association=association)
    for time in range(30):
        _, y, z, vx, vy, vz = inbound(time)
        targets: list[State] = [inbound(time), (450.0, y, z, vx, vy, vz)]
        false: list[State] = []
        for _ in range(28):
            x, y, z, vx, vy, vz = rng.uniform(
                [-3000, -3000, 50, -40, -40, -40], [3000, 3000, 500, 40, 40, 40]
            ).tolist()
            false.append((x, y, z, vx, vy, vz))
        plots = [plot(SensorKind.RADAR, time, state) for state in (*false, *targets)]
        fusion.receive(status(SensorKind.RADAR, time), plots)
        fusion.receive(status(SensorKind.RF, time), [])
        fusion.advance(time + 0.5)
    tracks = fusion.tracks_at(29.5)
    assert sorted(t.state[0] for t in tracks) == pytest.approx([300, 450], abs=6)
    assert sorted(t.track_id for t in tracks) == [1, 2]


def test_unknown_sensor_is_rejected() -> None:
    with pytest.raises(ValueError, match="unknown sensor: sonar"):
        tracker(sensors=("sonar",))


def test_unused_sensors_have_no_effect() -> None:
    alone = tracker(sensors=("radar",))
    feed(alone, range(10), rf=True)
    other = tracker(sensors=("radar",))
    feed(other, range(10), rf=False)
    assert alone.tracks_at(10) == other.tracks_at(10)


@pytest.fixture
def steady_only(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Reduce the three motion models to one, so that chi-square bounds apply exactly."""
    monkeypatch.setattr(motion, "INITIAL_WEIGHTS", np.array([1.0, 1e-9, 1e-9]))
    monkeypatch.setattr(motion, "_RATES", np.full((3, 3), 1e-9) - np.eye(3) * 1e-9)
    motion._models.cache_clear()
    yield
    motion._models.cache_clear()


@pytest.mark.req("SRS-PRF-07", "SRS-TRK-04")
@pytest.mark.usefixtures("steady_only")
def test_fused_uncertainty_is_honest_when_models_match() -> None:
    """Radar and RF at different times, with misses; errors must match the covariance."""
    rng = np.random.default_rng(11)
    runs, steps = 120, 16
    f, q = transition(0.5, motion.STEADY_DENSITY)
    root = np.linalg.cholesky(q)
    nees = []
    for _ in range(runs):
        # Start as the tracker assumes: unknown sideways speed and a modest climb.
        start = np.array([800.0, 2300.0, 150.0]) - [0, 0, 10]
        unit = start / np.linalg.norm(start)
        across = rng.normal(0, [20, 20, 4])
        velocity = -20 * unit + across - (across @ unit) * unit
        state = np.concatenate([start + np.array([0, 0, 10]), velocity])
        fusion = tracker()
        for half in range(2 * steps):
            kind = SensorKind.RF if half % 2 else SensorKind.RADAR
            time = half / 2
            x, y, z, vx, vy, vz = state.tolist()
            found = plot(kind, time, (x, y, z, vx, vy, vz))
            noisy = np.array(found.measurement) + rng.normal(0, SIGMA[kind])
            notched = kind is SensorKind.RADAR and abs(found.measurement[3]) < 2
            seen = half == 0 or (rng.random() < 0.95 and not notched)
            report = [found.model_copy(update={"measurement": tuple(noisy.tolist())})]
            fusion.receive(status(kind, time), report if seen else [])
            fusion.advance(time + 0.3)
            if half == 2 * steps - 1:
                break
            state = f @ state + root @ rng.normal(size=6)
        track = only(fusion.tracks_at(steps - 0.5))
        error = np.array(track.state) - state
        nees.append(float(error @ np.linalg.solve(np.array(track.covariance), error)))
    low, high = chi2.ppf([0.025, 0.975], 6 * len(nees)) / len(nees)
    assert low <= np.mean(nees) <= high
