import math

import pytest
from scipy.stats import binom

from cuas.contracts import Cue, ObjectClass, SensorKind, SensorSite, Track, TrackStatus
from cuas.detect.cueing import choose_cues
from cuas.scenario import Camera, Platform, Scenario, Target, Weather
from cuas.sim.camera import CameraSensor, camera_pd, channel_pd, pixels_on_target
from cuas.sim.world import World
from cuas.terrain import Building, Terrain

CLEAR = Camera(false_alarm_probability=0)
WEATHER = Weather()


def camera_at(
    reference: Scenario, range_m: float, terrain: Terrain | None = None, camera: Camera = CLEAR
) -> CameraSensor:
    """A camera at its reference position, with a hovering drone due north of it."""
    sensor = next(s for s in reference.sensors if s.kind is SensorKind.EO_IR)
    sensor = sensor.model_copy(update={"camera": camera})
    x, y, z = sensor.position
    drone = Target(
        id="d", platform=Platform.MULTIROTOR, speed_mps=0, waypoints=((x, y + range_m, z),)
    )
    changes = {"targets": (drone,), "terrain": terrain or Terrain()}
    scenario = reference.model_copy(update=changes)
    return CameraSensor(scenario, World(scenario), sensor)


def cue_to(reference: Scenario, azimuth_deg: float, time: float = 0.0) -> Cue:
    sensor = next(s for s in reference.sensors if s.kind is SensorKind.EO_IR)
    x, y, z = sensor.position
    a = math.radians(azimuth_deg)
    state = (x + 1000 * math.sin(a), y + 1000 * math.cos(a), z, 0.0, 0.0, 0.0)
    return Cue(sensor_id=sensor.id, track_id=1, time=time, state=state)


@pytest.mark.req("SRS-SEN-06")
def test_pixels_hand_worked() -> None:
    # 2 degrees over 1920 pixels is 18.2 microradians each; 0.35 m at 1 km is 350.
    assert pixels_on_target(CLEAR, 0.35, 1000, thermal=False) == pytest.approx(19.25, abs=0.01)
    assert pixels_on_target(CLEAR, 0.35, 1000, thermal=True) == pytest.approx(6.42, abs=0.01)


@pytest.mark.req("SRS-SEN-06")
def test_detection_falls_with_range_haze_and_darkness() -> None:
    assert camera_pd(CLEAR, WEATHER, 0.35, 500) > 0.99
    assert camera_pd(CLEAR, WEATHER, 0.35, 5000) < 0.05
    assert camera_pd(CLEAR, Weather(visibility_m=500), 0.35, 1000) < 0.1
    assert camera_pd(CLEAR, Weather(visibility_m=20), 0.35, 5000) == 0
    night = Weather(daylight=0)
    assert channel_pd(CLEAR, night, 0.35, 500, thermal=False) == 0
    assert camera_pd(CLEAR, night, 0.35, 500) > 0.8


@pytest.mark.req("SRS-SEN-06")
@pytest.mark.parametrize("range_m", [1000, 1700, 2400])
def test_detection_rate_matches_the_analytic_curve(reference: Scenario, range_m: float) -> None:
    camera = camera_at(reference, range_m)
    n = 3000
    hits = sum(bool(camera.scan(0.0, 0.0)) for _ in range(n))
    low, high = binom.interval(0.9999, n, camera_pd(CLEAR, reference.weather, 0.35, range_m))
    assert low <= hits <= high


@pytest.mark.req("SRS-SEN-06")
def test_camera_sees_only_inside_its_view(reference: Scenario) -> None:
    camera = camera_at(reference, 300)
    for degrees, seen in ((0, True), (0.9, True), (1.1, False), (180, False)):
        camera.azimuth = math.radians(degrees)
        assert bool(camera.scan(0.0, 0.0)) is seen
    camera.azimuth, camera.elevation = 0.0, math.radians(0.7)  # Beyond half the height.
    assert not camera.scan(0.0, 0.0)


@pytest.mark.req("SRS-SEN-06")
def test_camera_turns_at_a_limited_rate_the_short_way_round(reference: Scenario) -> None:
    camera = camera_at(reference, 300)
    camera.azimuth = math.radians(170)
    camera.cue(cue_to(reference, -170))
    camera.point(0.1)
    assert math.degrees(camera.azimuth) == pytest.approx(176)
    camera.point(0.2)
    assert math.degrees(camera.azimuth) == pytest.approx(-178)
    camera.point(1.0)
    assert math.degrees(camera.azimuth) == pytest.approx(-170)


def test_time_before_a_cue_does_not_count_as_turning_time(reference: Scenario) -> None:
    camera = camera_at(reference, 300)
    camera.cue(cue_to(reference, 90, time=5.0))
    camera.point(5.5)
    assert math.degrees(camera.azimuth) == pytest.approx(30)


@pytest.mark.req("SRS-SCN-05")
def test_camera_cannot_see_through_a_building(reference: Scenario) -> None:
    sensor = next(s for s in reference.sensors if s.kind is SensorKind.EO_IR)
    x, y, _ = sensor.position
    wall = Terrain(buildings=(Building(centre=(x, y + 150), size=(50, 10), height_m=100),))
    assert camera_at(reference, 300).scan(0.0, 0.0)
    camera = camera_at(reference, 300, wall)
    assert not any(camera.scan(0.0, 0.0) for _ in range(50))


def test_false_alarms_appear_inside_the_view(reference: Scenario) -> None:
    camera = camera_at(reference, 300, camera=Camera(false_alarm_probability=1))
    camera.azimuth = math.radians(90)
    for _ in range(100):
        (plot,) = camera.scan(0.0, 0.0)
        assert abs(math.degrees(plot.measurement[0]) - 90) <= 1


def track(track_id: int, x: float) -> Track:
    identity = tuple(tuple(float(i == j) for j in range(6)) for i in range(6))
    return Track(
        track_id=track_id,
        time=3.0,
        status=TrackStatus.CONFIRMED,
        state=(x, 0.0, 50.0, 0.0, 0.0, 0.0),
        covariance=identity,
        class_probabilities=dict.fromkeys(ObjectClass, 0.25),
        sensor_ids=("rad",),
    )


def test_every_camera_is_cued_to_the_nearest_track() -> None:
    sites = [
        SensorSite(
            sensor_id=name, sensor_kind=kind, position=(0, 0, 0), coverage_m=3000, period_s=1
        )
        for name, kind in (("cam", SensorKind.EO_IR), ("rad", SensorKind.RADAR))
    ]
    assert choose_cues(sites, []) == []
    (cue,) = choose_cues(sites, [track(1, 900), track(2, 300)])
    assert (cue.sensor_id, cue.track_id, cue.time) == ("cam", 2, 3.0)
