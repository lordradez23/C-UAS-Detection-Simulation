"""When each sensor fires, and when its report reaches the detection pipeline."""

import heapq
from collections.abc import Iterator
from dataclasses import dataclass

from cuas.contracts import Plot, SensorHealth, SensorKind, SensorStatus
from cuas.rng import stream
from cuas.scenario import Scenario
from cuas.sim.radar import IdealRadar


@dataclass(frozen=True)
class SensorReport:
    """One sensor's output from one firing: its status and anything it detected."""

    status: SensorStatus
    plots: tuple[Plot, ...] = ()


def sensor_reports(scenario: Scenario) -> Iterator[SensorReport]:
    """Yield reports in arrival order, as the pipeline would receive them.

    Time is counted in whole steps, so long runs do not accumulate rounding error.
    Reports still in transit when the scenario ends are not delivered.
    """
    steps = round(scenario.duration_s / scenario.step_s)
    latency = {s.id: stream(scenario.seed, "sensor", s.id, "latency") for s in scenario.sensors}
    radars = {s.id: IdealRadar(scenario, s) for s in scenario.sensors if s.kind is SensorKind.RADAR}
    in_transit: list[tuple[float, str, int, SensorReport]] = []

    for step in range(steps + 1):
        now = step * scenario.step_s
        for sensor in scenario.sensors:
            if step % round(sensor.period_s / scenario.step_s) == 0:
                jitter = sensor.latency_jitter_s * float(latency[sensor.id].random())
                arrival = now + sensor.latency_s + jitter
                status = SensorStatus(
                    sensor_id=sensor.id,
                    sensor_kind=sensor.kind,
                    measured_at=now,
                    arrived_at=arrival,
                    health=SensorHealth.OK,
                    coverage_m=sensor.coverage_m,
                )
                radar = radars.get(sensor.id)
                plots = tuple(radar.scan(now, arrival)) if radar else ()
                heapq.heappush(in_transit, (arrival, sensor.id, step, SensorReport(status, plots)))
        while in_transit and in_transit[0][0] <= now:
            yield heapq.heappop(in_transit)[3]
