import math
from itertools import pairwise
from typing import Any

import numpy as np
import pytest

from cuas.flightpath import MAX_ACCELERATION, FollowTerrain, Loiter, Weave, flown_path
from cuas.scenario import Platform, ScenarioError, Target, parse_scenario
from cuas.sim.world import Flight
from cuas.terrain import Building, Hill, Terrain, ground_height

LEG = ((0.0, 3000.0, 100.0), (0.0, 0.0, 100.0))
HILLS = Terrain(
    hills=(Hill(centre=(0, 1800), height_m=80, radius_m=200),),
    buildings=(Building(centre=(0, 600), size=(100, 40), height_m=30),),
)


@pytest.mark.req("SRS-SCN-03")
def test_loitering_circles_the_last_waypoint() -> None:
    path = np.array(flown_path(LEG, Loiter(kind="loiter", radius_m=150, turns=2), 15, Terrain()))
    circle = path[1:]
    assert np.linalg.norm(circle[:, :2], axis=1) == pytest.approx(150)
    assert circle[:, 2] == pytest.approx(100)
    # It joins the circle at the point nearest to where it comes from.
    assert circle[0] == pytest.approx([0, 150, 100])
    around = sum(math.dist(a, b) for a, b in pairwise(circle))
    assert around == pytest.approx(2 * 2 * math.pi * 150, rel=0.01)


@pytest.mark.req("SRS-SCN-03")
def test_weaving_swings_to_both_sides_and_passes_every_waypoint() -> None:
    route = (*LEG, (1000.0, 0.0, 60.0))
    path = np.array(
        flown_path(route, Weave(kind="evasive", swing_m=40, period_s=12), 20, Terrain())
    )
    first = path[: int(np.argmin(np.linalg.norm(path - LEG[1], axis=1)))]
    assert first[:, 0].max() == pytest.approx(40, abs=1)
    assert first[:, 0].min() == pytest.approx(-40, abs=1)
    for waypoint in route:
        assert np.linalg.norm(path - waypoint, axis=1).min() < 1e-6


@pytest.mark.req("SRS-SCN-03")
def test_terrain_following_never_comes_closer_than_asked() -> None:
    how = FollowTerrain(kind="terrain_following", clearance_m=20)
    path = np.array(flown_path(LEG, how, 25, HILLS))
    ground = ground_height(HILLS, path[:, 0], path[:, 1])
    over_building = np.abs(path[:, 1] - 600) <= 20
    ground = np.where(over_building, np.maximum(ground, 30), ground)
    clearance = path[:, 2] - ground
    assert clearance.min() >= 20 - 1e-6
    assert path[0, 2] == pytest.approx(20, abs=0.5)  # hugs level ground
    assert path[:, 2].max() < 80 + 20 + 1


@pytest.mark.req("SRS-SCN-03")
@pytest.mark.parametrize(
    "how",
    [
        Loiter(kind="loiter", radius_m=60),
        Weave(kind="evasive", swing_m=30, period_s=10),
        FollowTerrain(kind="terrain_following", clearance_m=25),
    ],
)
def test_speed_and_acceleration_stay_within_limits(how: Any) -> None:
    drone = Target(id="d", platform=Platform.MULTIROTOR, speed_mps=18, waypoints=LEG, manoeuvre=how)
    flight = Flight(drone, HILLS)
    times = np.arange(1, 140, 0.5)
    states = np.array([flight(t) for t in times])
    moving = np.linalg.norm(states[:, 3:], axis=1)
    assert moving == pytest.approx(18)
    turning = np.linalg.norm(np.diff(states[:, 3:], axis=0), axis=1) / 0.5
    # Joining the circle is a corner, like any waypoint; the rest must be flyable.
    assert np.sort(turning)[:-2].max() <= MAX_ACCELERATION


@pytest.mark.req("SRS-SCN-02", "SRS-SCN-03")
@pytest.mark.parametrize(
    ("manoeuvre", "message"),
    [
        ("{kind: loiter, radius_m: 5}", "cannot circle"),
        ("{kind: evasive, swing_m: 200, period_s: 4}", "beyond any drone"),
        ("{kind: loop}", "manoeuvre"),
        ("{kind: loiter, radius_m: 3000}", "flies through a hill"),
    ],
)
def test_impossible_flights_are_refused(manoeuvre: str, message: str) -> None:
    text = f"""
name: odd
seed: 1
duration_s: 10
site: {{name: s, zones: [{{id: c, kind: critical, area: {{shape: circle, radius_m: 100}}}}]}}
sensors: [{{id: r, kind: radar, period_s: 1, coverage_m: 5000}}]
terrain: {{hills: [{{centre: [2000, -2300], height_m: 300, radius_m: 200}}]}}
targets:
  - id: d
    platform: multirotor
    speed_mps: 18
    waypoints: [[0, 3000, 100], [0, 0, 100]]
    manoeuvre: {manoeuvre}
"""
    with pytest.raises(ScenarioError, match=message):
        parse_scenario(text)
