import math
from typing import Any

import numpy as np
import pytest
from scipy.stats import binom, norm

from cuas.contracts import SensorKind
from cuas.scenario import Platform, Rf, Scenario, Target
from cuas.sim.rf import RfSensor, rf_snr_db
from cuas.sim.world import World
from cuas.terrain import Building, Terrain

QUIET = Rf(background_emitters=0)


def receiver(
    reference: Scenario,
    range_m: float,
    *,
    emitting: bool = True,
    rf: Rf = QUIET,
    terrain: Terrain | None = None,
) -> RfSensor:
    sensor = next(s for s in reference.sensors if s.kind is SensorKind.RF)
    x, y, z = sensor.position
    sensor = sensor.model_copy(update={"rf": rf, "coverage_m": 50_000})
    drone = Target(
        id="d",
        platform=Platform.MULTIROTOR,
        speed_mps=0,
        waypoints=((x, y + range_m, z),),
        emitting=emitting,
    )
    changes: dict[str, Any] = {"targets": (drone,), "terrain": terrain or Terrain()}
    scenario = reference.model_copy(update=changes)
    return RfSensor(scenario, World(scenario), sensor)


@pytest.mark.req("SRS-SEN-04")
def test_link_budget_hand_worked_and_scaling() -> None:
    # 5 km at 2.44 GHz: path loss 114.2 dB; noise -174 + 70 + 6 = -98 dBm.
    # 20 + 6 - 114.2 + 98 = 9.8 dB.
    assert rf_snr_db(QUIET, 20, 5000) == pytest.approx(9.8, abs=0.1)
    assert rf_snr_db(QUIET, 20, 10000) == pytest.approx(9.8 - 6.02, abs=0.1)
    assert rf_snr_db(QUIET, 20, 5000, hidden=True) == pytest.approx(9.8 - 20, abs=0.1)


@pytest.mark.req("SRS-SEN-04")
@pytest.mark.parametrize("range_m", [4000, 7700, 14000])
def test_detection_rate_matches_the_analytic_curve(reference: Scenario, range_m: float) -> None:
    sensor = receiver(reference, range_m)
    n = 3000
    hits = sum(bool(sensor.scan(0.0, 0.0)) for _ in range(n))
    expected = norm.cdf((rf_snr_db(QUIET, 20, range_m) - 6) / 4)
    low, high = binom.interval(0.9999, n, expected)
    assert low <= hits <= high


@pytest.mark.req("SRS-SEN-04")
def test_silent_drone_is_never_heard(reference: Scenario) -> None:
    sensor = receiver(reference, 500, emitting=False)
    assert not any(sensor.scan(0.0, 0.0) for _ in range(500))


@pytest.mark.req("SRS-SEN-04")
def test_buildings_weaken_but_do_not_always_block_radio(reference: Scenario) -> None:
    sensor = next(s for s in reference.sensors if s.kind is SensorKind.RF)
    x, y, _ = sensor.position
    wall = Terrain(buildings=(Building(centre=(x, y + 200), size=(400, 10), height_m=200),))
    near, far = receiver(reference, 400, terrain=wall), receiver(reference, 5000, terrain=wall)
    assert sum(bool(near.scan(0.0, 0.0)) for _ in range(300)) > 250
    assert sum(bool(far.scan(0.0, 0.0)) for _ in range(300)) < 10


def test_stated_bearing_accuracy_is_honest(reference: Scenario) -> None:
    sensor = receiver(reference, 3000)
    plots = [p for _ in range(4000) for p in sensor.scan(0.0, 0.0)]
    errors = np.array([p.measurement[0] / math.sqrt(p.covariance[0][0]) for p in plots])
    assert abs(errors.mean()) < 4 / math.sqrt(len(plots))
    assert abs(errors.std() - 1) < 4 / math.sqrt(2 * len(plots))


@pytest.mark.req("SRS-SEN-04")
def test_background_emitters_give_false_bearings_from_fixed_places(reference: Scenario) -> None:
    rf = Rf(background_emitters=3, background_probability=0.02)
    sensor = receiver(reference, 500, emitting=False, rf=rf)
    n = 5000
    bearings = [p.measurement[0] for _ in range(n) for p in sensor.scan(0.0, 0.0)]
    low, high = binom.interval(0.9999, 3 * n, 0.02)
    assert low <= len(bearings) <= high
    assert len({round(b / 0.5) for b in bearings}) <= 6  # three clusters, some split in two
