import pytest

from cuas.airspace import Circle, Zone, ZoneKind
from cuas.contracts import ObjectClass, SensorKind, SensorSite, Track, TrackStatus
from cuas.detect.cueing import choose_cues, priority

ZONES = [Zone(id="z", kind=ZoneKind.CRITICAL, area=Circle(shape="circle", radius_m=500))]


def track(track_id: int, y: float, vy: float, known: float = 0.0) -> Track:
    identity = tuple(tuple(float(i == j) for j in range(6)) for i in range(6))
    return Track(
        track_id=track_id,
        time=3.0,
        status=TrackStatus.CONFIRMED,
        state=(0.0, y, 50.0, 0.0, vy, 0.0),
        covariance=identity,
        class_probabilities={
            ObjectClass.DRONE: 0.0,
            ObjectClass.BIRD: known,
            ObjectClass.AIRCRAFT: 0.0,
            ObjectClass.UNKNOWN: 1 - known,
        },
        sensor_ids=("rad",),
    )


def site(name: str, kind: SensorKind) -> SensorSite:
    return SensorSite(
        sensor_id=name, sensor_kind=kind, position=(0, 0, 0), coverage_m=3000, period_s=1
    )


@pytest.mark.req("SRS-TRK-08")
def test_urgent_and_unidentified_tracks_come_first() -> None:
    assert priority(track(1, 1000, -20), ZONES) > priority(track(2, 2000, -20), ZONES)
    assert priority(track(1, 2000, -40), ZONES) > priority(track(2, 1500, 0), ZONES)
    assert priority(track(1, 1500, -20), ZONES) > priority(track(2, 1000, -20, known=0.95), ZONES)


@pytest.mark.req("SRS-TRK-08")
def test_only_cameras_are_cued() -> None:
    sites = [site("cam", SensorKind.EO_IR), site("rad", SensorKind.RADAR)]
    assert choose_cues(sites, ZONES, []) == []
    (cue,) = choose_cues(sites, ZONES, [track(1, 2900, -10), track(2, 1300, -10)])
    assert (cue.sensor_id, cue.track_id, cue.time) == ("cam", 2, 3.0)
