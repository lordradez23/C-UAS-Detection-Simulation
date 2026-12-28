import math

import numpy as np
import pytest
from scipy.stats import binom, norm

from cuas.contracts import SensorKind
from cuas.scenario import Acoustic, Platform, Scenario, Sensor, Target, Weather
from cuas.sim.acoustic import AcousticSensor, acoustic_snr_db, heard_state
from cuas.sim.world import World
from cuas.terrain import Building, Terrain

QUIET = Acoustic(false_alarm_probability=0)


def site(reference: Scenario) -> Sensor:
    return next(s for s in reference.sensors if s.kind is SensorKind.ACOUSTIC)


def array(
    reference: Scenario, range_m: float, acoustic: Acoustic = QUIET, terrain: Terrain | None = None
) -> AcousticSensor:
    sensor = site(reference).model_copy(update={"acoustic": acoustic})
    x, y, z = sensor.position
    drone = Target(
        id="d", platform=Platform.MULTIROTOR, speed_mps=0, waypoints=((x, y + range_m, z),)
    )
    changes = {"targets": (drone,), "terrain": terrain or Terrain()}
    scenario = reference.model_copy(update=changes)
    return AcousticSensor(scenario, World(scenario), sensor)


@pytest.mark.req("SRS-SEN-05")
def test_sound_level_hand_worked() -> None:
    # 75 - 46 (spreading over 200 m) - 1 (air) - 45 (ambient) + 24 (gains) = 7 dB.
    assert acoustic_snr_db(QUIET, Weather(), 75, 200) == pytest.approx(7.0, abs=0.05)


@pytest.mark.req("SRS-SCN-06")
def test_noise_and_wind_drown_the_sound() -> None:
    calm = acoustic_snr_db(QUIET, Weather(), 75, 200)
    assert acoustic_snr_db(QUIET, Weather(ambient_noise_db=55), 75, 200) == calm - 10
    assert acoustic_snr_db(QUIET, Weather(wind_mps=(3, 0)), 75, 200) == calm
    assert acoustic_snr_db(QUIET, Weather(wind_mps=(6, 8)), 75, 200) == calm - 1.5 * 7


@pytest.mark.req("SRS-SEN-05")
@pytest.mark.parametrize("range_m", [120, 215, 350])
def test_detection_rate_matches_the_analytic_curve(reference: Scenario, range_m: float) -> None:
    sensor = array(reference, range_m)
    n = 3000
    hits = sum(bool(sensor.scan(10.0, 10.0)) for _ in range(n))
    expected = norm.cdf((acoustic_snr_db(QUIET, reference.weather, 75, range_m) - 6) / 3)
    low, high = binom.interval(0.9999, n, expected)
    assert low <= hits <= high


@pytest.mark.req("SRS-SEN-05")
def test_sound_points_to_where_the_drone_was(reference: Scenario) -> None:
    sensor = site(reference)
    x, y, z = sensor.position
    # Crossing 343 m away at 20 m/s, so the sound is about 1 s old and 20 m behind.
    drone = Target(
        id="d",
        platform=Platform.MULTIROTOR,
        speed_mps=20,
        waypoints=((x - 200, y + 343, z), (x + 200, y + 343, z)),
    )
    world = World(reference.model_copy(update={"targets": (drone,)}))
    heard = heard_state(world.objects[0], sensor, 10.0)
    assert heard is not None
    delay = 10.0 - (heard[0] - (x - 200)) / 20
    assert delay == pytest.approx(math.dist(heard[:3], sensor.position) / 343, abs=1e-4)
    assert heard[0] == pytest.approx(x - 20, abs=0.1)
    assert heard_state(world.objects[0], sensor, 0.5) is None  # Nothing has arrived yet.


def test_stated_accuracy_is_honest(reference: Scenario) -> None:
    sensor = array(reference, 100)
    plots = [p for _ in range(3000) for p in sensor.scan(10.0, 10.0)]
    sigma = np.sqrt([p.covariance[0][0] for p in plots])
    errors = np.array([p.measurement for p in plots]) / sigma[:, None]
    assert np.all(np.abs(errors.mean(axis=0)) < 4 / math.sqrt(len(plots)))
    assert np.all(np.abs(errors.std(axis=0) - 1) < 4 / math.sqrt(2 * len(plots)))


@pytest.mark.req("SRS-SCN-05")
def test_building_muffles_sound(reference: Scenario) -> None:
    x, y, _ = site(reference).position
    wall = Terrain(buildings=(Building(centre=(x, y + 75), size=(200, 10), height_m=100),))
    clear, muffled = array(reference, 150), array(reference, 150, terrain=wall)
    heard = [sum(bool(a.scan(10.0, 10.0)) for _ in range(300)) for a in (clear, muffled)]
    assert heard[0] > 200
    assert heard[1] < 20


def test_false_alarm_rate(reference: Scenario) -> None:
    sensor = array(reference, 5000, Acoustic(false_alarm_probability=0.05))
    n = 4000
    count = sum(len(sensor.scan(10.0, 10.0)) for _ in range(n))
    low, high = binom.interval(0.9999, n, 0.05)
    assert low <= count <= high
