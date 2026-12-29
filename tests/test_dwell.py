import math

import numpy as np
import pytest

from cuas.contracts import DwellRequest
from cuas.scenario import Fault, Platform, Radar, Scenario, Target
from cuas.sim.dwell import DwellingRadar, allocate_dwells, make_dwelling_radar
from cuas.sim.signal import _edge_echo, signature_power, synthesise
from cuas.sim.simulator import Simulator
from cuas.sim.world import World
from cuas.terrain import Building, Terrain

RADAR = Radar()


def request(track_id: int, bearing: float, priority: float = 1.0) -> DwellRequest:
    state = (1000 * math.sin(bearing), 1000 * math.cos(bearing), 60.0, 0.0, 0.0, 0.0)
    return DwellRequest(
        sensor_id="radar-1", track_id=track_id, time=0, state=state, priority=priority
    )


def one_drone(reference: Scenario, speed: float = 15.0, **changes: object) -> Scenario:
    ways = ((0.0, 600.0, 60.0), (0.0, 0.0, 60.0)) if speed else ((0.0, 600.0, 60.0),)
    drone = Target(id="d", platform=Platform.MULTIROTOR, speed_mps=speed, waypoints=ways)
    return reference.model_copy(update={"targets": (drone,), "flocks": (), **changes})


def stare(scenario: Scenario, y: float = 600.0, vy: float = -15.0) -> tuple[float, float]:
    """Mean body and rotor power in dB over 20 dwells aimed at (0, y)."""
    radar = DwellingRadar(scenario, World(scenario), scenario.sensors[0])
    wanted = DwellRequest(
        sensor_id="radar-1", track_id=1, time=0, state=(0, y, 60, 0, vy, 0), priority=1
    )
    body, rotors = [], []
    for _ in range(20):
        radar._next = 0.0
        (seen,) = radar.dwell([wanted], 0.0, 0.1)
        power = 10 ** (seen.power_db / 10)
        body.append(power[np.abs(seen.velocity) < 2].mean())
        rotors.append(power[np.abs(seen.velocity) > 15].mean())
    return 10 * math.log10(np.mean(body)), 10 * math.log10(np.mean(rotors))


@pytest.mark.req("SRS-SEN-03")
def test_long_dwells_fit_in_the_time_left_after_searching(reference: Scenario) -> None:
    sensor = reference.sensors[0]
    north_east = [request(i, 0.1 * i, priority=i) for i in range(1, 7)]
    south = request(9, math.pi, priority=0)
    granted = allocate_dwells(sensor, RADAR, [*north_east, south])
    assert [g.track_id for g in granted] == [6, 5, 4, 9]
    busiest = RADAR.search_time_s + 3 * RADAR.track_dwell_s
    assert busiest <= sensor.period_s < busiest + RADAR.track_dwell_s
    hurried = sensor.model_copy(update={"period_s": 0.7})
    assert allocate_dwells(hurried, RADAR, north_east) == []


@pytest.mark.req("SRS-SEN-07")
def test_dwell_shows_body_and_rotors(reference: Scenario) -> None:
    body, rotors = stare(one_drone(reference))
    assert body > 25
    assert 3 < rotors < body - 10


@pytest.mark.req("SRS-SEN-07")
def test_hovering_drone_shows_only_its_rotors(reference: Scenario) -> None:
    body, rotors = stare(one_drone(reference, speed=0.0), vy=0.0)
    assert body < 5  # removed with the ground clutter
    assert rotors > 3


def test_dwell_on_nothing_shows_noise(reference: Scenario) -> None:
    wall = Terrain(buildings=(Building(centre=(0, 300), size=(100, 10), height_m=200),))
    for levels in (
        stare(one_drone(reference), y=900),
        stare(one_drone(reference, terrain=wall)),
    ):
        assert levels == pytest.approx((0, 0), abs=0.5)


def test_velocity_is_counted_from_the_body() -> None:
    iq = synthesise(
        RADAR,
        Platform.MULTIROTOR,
        1.0,
        np.array([0.0, 500, 0]),
        np.array([0.0, -20, 0]),
        0.1,
        np.random.default_rng(1),
        moving_parts=False,
    )
    velocity, power = signature_power(RADAR, iq, -17.0)
    assert velocity[power.mean(axis=1).argmax()] == pytest.approx(-3.0, abs=0.7)


def test_simulator_delivers_dwells_late_and_once_per_period(reference: Scenario) -> None:
    simulator = Simulator(one_drone(reference))
    simulator.advance()
    simulator.dwell([request(1, 0.0)])
    simulator.dwell([request(2, 0.0)])  # too soon
    assert simulator.signatures() == []
    for _ in range(4):
        simulator.advance()
    (signature,) = simulator.signatures()
    assert (signature.track_id, signature.measured_at) == (1, 0.0)
    assert simulator.signatures() == []


@pytest.mark.req("SRS-TRK-07")
def test_failed_or_ideal_radar_grants_no_dwells(reference: Scenario) -> None:
    fault = Fault(sensor="radar-1", failed=True)
    simulator = Simulator(one_drone(reference, faults=(fault,)))
    simulator.advance()
    simulator.dwell([request(1, 0.0)])
    simulator.advance()
    assert simulator._signatures == []
    rf = reference.sensors[1]
    assert make_dwelling_radar(reference, World(reference), rf) is None


def test_an_edge_equals_the_sum_of_its_points() -> None:
    slope = np.array([0.0, 1e-12, 0.3, -0.9])
    root = np.array([0.0, 0.1, -0.2, 0.05])
    points = (np.arange(40) + 0.5) * 0.15 / 40
    one_by_one = np.exp(-1j * 394 * (root + points[:, None] * slope)).sum(axis=0)
    assert _edge_echo(394, root, slope, 0.15, 40) == pytest.approx(one_by_one, rel=1e-9)
