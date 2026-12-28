"""When each sensor fires, and when its report reaches the detection pipeline."""

import heapq
from collections.abc import Iterator

from cuas.contracts import SensorHealth, SensorStatus
from cuas.rng import stream
from cuas.scenario import Scenario


def sensor_reports(scenario: Scenario) -> Iterator[SensorStatus]:
    """Yield status reports in arrival order, as the pipeline would receive them.

    Time is counted in whole steps, so long runs do not accumulate rounding error.
    Reports still in transit when the scenario ends are not delivered.
    """
    steps = round(scenario.duration_s / scenario.step_s)
    noise = {s.id: stream(scenario.seed, "sensor", s.id, "latency") for s in scenario.sensors}
    in_transit: list[tuple[float, str, int, SensorStatus]] = []

    for step in range(steps + 1):
        now = step * scenario.step_s
        for sensor in scenario.sensors:
            if step % round(sensor.period_s / scenario.step_s) == 0:
                jitter = sensor.latency_jitter_s * float(noise[sensor.id].random())
                arrival = now + sensor.latency_s + jitter
                report = SensorStatus(
                    sensor_id=sensor.id,
                    sensor_kind=sensor.kind,
                    measured_at=now,
                    arrived_at=arrival,
                    health=SensorHealth.OK,
                    coverage_m=sensor.coverage_m,
                )
                heapq.heappush(in_transit, (arrival, sensor.id, step, report))
        while in_transit and in_transit[0][0] <= now:
            yield heapq.heappop(in_transit)[3]
