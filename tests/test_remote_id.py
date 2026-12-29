import math

import numpy as np
import pytest

from cuas.airspace import ApprovedFlight, Circle
from cuas.contracts import RemoteIdReport, SensorKind
from cuas.scenario import (
    Broadcast,
    Fault,
    Platform,
    RemoteId,
    Scenario,
    ScenarioError,
    Target,
    parse_scenario,
)
from cuas.sim.rf import rf_pd, rf_snr_db
from cuas.sim.simulator import Simulator
from cuas.terrain import Building, Terrain


def drone(name: str, x: float, broadcast: Broadcast | None, **more: object) -> Target:
    return Target.model_validate(
        {
            "id": name,
            "platform": Platform.MULTIROTOR,
            "speed_mps": 10,
            "waypoints": [(x, 800, 100), (x, 200, 100)],
            "broadcast": broadcast,
            **more,
        }
    )


def listen(site: Scenario, *targets: Target, **changes: object) -> list[RemoteIdReport]:
    receivers = tuple(s for s in site.sensors if s.kind is SensorKind.REMOTE_ID)
    simulator = Simulator(
        site.model_copy(
            update={"targets": targets, "sensors": receivers, "duration_s": 40.0, **changes}
        )
    )
    return [
        r for _ in range(simulator.steps + 1) for s in simulator.advance() for r in s.identities
    ]


@pytest.mark.req("SRS-SCN-09")
def test_identities_are_correct_absent_or_falsified(reference: Scenario) -> None:
    reports = listen(
        reference,
        drone("honest", -300, Broadcast(claimed_id="SURVEY-1")),
        drone("silent", 0, None),
        drone("liar", 300, Broadcast(claimed_id="SURVEY-2", offset_m=(1000, 0, 0))),
    )
    heard = {
        name: [r for r in reports if r.claimed_id == name] for name in ("SURVEY-1", "SURVEY-2")
    }
    assert len(reports) == sum(map(len, heard.values()))
    assert all(len(own) >= 35 for own in heard.values())
    for name, real_x, claimed_x in (("SURVEY-1", -300, -300), ("SURVEY-2", 300, 1300)):
        for report in heard[name]:
            y = 800 - 10 * report.measured_at
            assert math.dist(report.claimed_position, (claimed_x, y, 100)) < 25
            assert report.claimed_velocity == pytest.approx((0, -10, 0))
            # The antenna is not fooled about where the message came from.
            error = report.bearing - math.atan2(real_x, y)
            assert abs(error) < 5 * report.bearing_sigma


def test_reception_fades_with_distance_and_behind_buildings(reference: Scenario) -> None:
    def chance(distance: float) -> float:
        settings = RemoteId()
        return rf_pd(settings, rf_snr_db(settings, settings.eirp_dbm, distance))

    assert chance(500) > 0.99
    assert 0.4 < chance(3500) < 0.6
    wall = Terrain(buildings=(Building(centre=(0, 100), size=(300, 20), height_m=90),))
    target = drone("a", 0, Broadcast(claimed_id="A"))
    clear, hidden = listen(reference, target), listen(reference, target, terrain=wall)
    assert len(hidden) < len(clear)


@pytest.mark.req("SRS-EXP-02")
def test_one_broadcaster_does_not_change_anothers_reports(reference: Scenario) -> None:
    a, b = (drone(n, x, Broadcast(claimed_id=n)) for n, x in (("a", -300.0), ("b", 300.0)))
    alone = listen(reference, a)
    assert [r for r in listen(reference, a, b) if r.claimed_id == "a"] == alone


def test_faults_affect_the_receiver(reference: Scenario) -> None:
    target = drone("a", 0, Broadcast(claimed_id="A"))
    failed = Fault(sensor="id-1", failed=True, start_s=20)
    assert max(r.measured_at for r in listen(reference, target, faults=(failed,))) < 20
    turned = Fault(sensor="id-1", azimuth_bias_deg=30, drop_fraction=0.5)
    clear, spoiled = listen(reference, target), listen(reference, target, faults=(turned,))
    assert 5 < len(spoiled) < len(clear) - 5
    assert np.mean([r.bearing for r in spoiled]) == pytest.approx(math.radians(30), abs=0.05)


def test_truth_says_authorised_only_inside_the_approval(reference: Scenario) -> None:
    flight = ApprovedFlight(
        id="SURVEY-1", area=Circle(shape="circle", centre=(0, 800), radius_m=200), end_s=60
    )
    scenario = reference.model_copy(
        update={
            "approved_flights": (flight,),
            "targets": (drone("a", 0, None, approval="SURVEY-1"), drone("b", 50, None)),
        }
    )
    world = Simulator(scenario).world
    states = {time: [t.authorised for t in world.truth(time)] for time in (0, 19, 21)}
    assert states == {0: [True, False], 19: [True, False], 21: [False, False]}


@pytest.mark.req("SRS-SCN-02")
def test_an_unknown_approval_is_rejected(reference: Scenario) -> None:
    text = reference.model_copy(
        update={"targets": (drone("a", 0, None, approval="NOBODY"),)}
    ).model_dump_json()
    with pytest.raises(ScenarioError, match="no approved flight 'NOBODY'"):
        parse_scenario(text)
