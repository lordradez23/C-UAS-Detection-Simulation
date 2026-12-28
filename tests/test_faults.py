import math
from collections.abc import Iterator

import pytest

from cuas.contracts import Cue, SensorHealth, SensorKind
from cuas.scenario import Fault, Scenario
from cuas.sim.simulator import SensorReport, Simulator


def reports(scenario: Scenario, sensor_id: str, inject: Fault | None = None) -> list[SensorReport]:
    def deliver() -> Iterator[SensorReport]:
        simulator = Simulator(scenario)
        for _ in range(simulator.steps + 1):
            if inject and simulator.time == pytest.approx(inject.start_s - 1):
                simulator.inject(inject)
            yield from simulator.advance()

    found = [r for r in deliver() if r.status.sensor_id == sensor_id]
    return sorted(found, key=lambda r: r.status.measured_at)


def with_fault(scenario: Scenario, fault: Fault) -> Scenario:
    return scenario.model_copy(update={"faults": (fault,)})


@pytest.fixture
def short(reference: Scenario) -> Scenario:
    return reference.model_copy(update={"duration_s": 30.0})


@pytest.mark.req("SRS-SEN-08")
def test_failed_sensor_reports_failure_then_recovers_unchanged(short: Scenario) -> None:
    fault = Fault(sensor="radar-1", start_s=10, end_s=20, failed=True)
    healthy, faulty = reports(short, "radar-1"), reports(with_fault(short, fault), "radar-1")
    for before, after in zip(healthy, faulty, strict=True):
        if 10 <= after.status.measured_at < 20:
            assert after.status.health is SensorHealth.FAILED
            assert not after.plots
        else:
            assert after == before


@pytest.mark.req("SRS-SEN-08")
@pytest.mark.parametrize(("sensor", "axis"), [("radar-1", 1), ("rf-1", 0)])
def test_bias_turns_every_bearing(short: Scenario, sensor: str, axis: int) -> None:
    fault = Fault(sensor=sensor, azimuth_bias_deg=5)
    pairs = zip(reports(short, sensor), reports(with_fault(short, fault), sensor), strict=True)
    count = 0
    for before, after in pairs:
        assert after.status.health is SensorHealth.OK
        for a, b in zip(before.plots, after.plots, strict=True):
            turn = math.remainder(b.measurement[axis] - a.measurement[axis], 2 * math.pi)
            assert turn == pytest.approx(math.radians(5))
            count += 1
    assert count > 10


@pytest.mark.req("SRS-SEN-08")
def test_degraded_sensor_loses_the_stated_share_silently(short: Scenario) -> None:
    fault = Fault(sensor="radar-1", drop_fraction=0.5)
    before = sum(len(r.plots) for r in reports(short, "radar-1"))
    after = reports(with_fault(short, fault), "radar-1")
    kept = sum(len(r.plots) for r in after)
    assert abs(kept - before / 2) < 4 * math.sqrt(before / 4)
    assert all(r.status.health is SensorHealth.OK for r in after)


@pytest.mark.req("SRS-SEN-08")
def test_delay_arrives_late_but_keeps_its_measurement_time(short: Scenario) -> None:
    fault = Fault(sensor="radar-1", extra_latency_s=2)
    before, after = reports(short, "radar-1"), reports(with_fault(short, fault), "radar-1")
    assert len(before) - len(after) == 2  # Still in transit at the end.
    for a, b in zip(before, after, strict=False):
        assert b.status.measured_at == a.status.measured_at
        assert b.status.arrived_at == pytest.approx(a.status.arrived_at + 2)


@pytest.mark.req("SRS-SEN-08")
def test_fault_injected_while_running_equals_one_in_the_scenario(short: Scenario) -> None:
    fault = Fault(sensor="radar-1", start_s=10, failed=True)
    planned = reports(with_fault(short, fault), "radar-1")
    assert reports(short, "radar-1", inject=fault) == planned


def test_unknown_sensor_and_unsteerable_sensor(short: Scenario) -> None:
    simulator = Simulator(short)
    with pytest.raises(ValueError, match="no sensor is called"):
        simulator.inject(Fault(sensor="nope", failed=True))
    state = (0.0, 100.0, 0.0, 0.0, 0.0, 0.0)
    simulator.cue(Cue(sensor_id="radar-1", track_id=1, time=0, state=state))  # Ignored.


def test_every_kind_of_sensor_reports(short: Scenario) -> None:
    simulator = Simulator(short)
    kinds = {r.status.sensor_kind for _ in range(100) for r in simulator.advance()}
    assert kinds == set(SensorKind)
