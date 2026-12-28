"""Runs the world and its sensors forward, one time step at a time."""

import heapq
from dataclasses import dataclass

from cuas.contracts import Cue, Plot, SensorHealth, SensorKind, SensorStatus
from cuas.rng import stream
from cuas.scenario import Scenario, Sensor
from cuas.sim.acoustic import AcousticSensor
from cuas.sim.camera import CameraSensor
from cuas.sim.echo import SensorModel
from cuas.sim.radar import make_radar
from cuas.sim.rf import RfSensor
from cuas.sim.world import World


@dataclass(frozen=True)
class SensorReport:
    """One sensor's output from one firing: its status and anything it detected."""

    status: SensorStatus
    plots: tuple[Plot, ...] = ()


def _make_sensor(scenario: Scenario, world: World, sensor: Sensor) -> SensorModel:
    match sensor.kind:
        case SensorKind.RADAR:
            return make_radar(scenario, world, sensor)
        case SensorKind.RF:
            return RfSensor(scenario, world, sensor)
        case SensorKind.ACOUSTIC:
            return AcousticSensor(scenario, world, sensor)
        case SensorKind.EO_IR:
            return CameraSensor(scenario, world, sensor)


class Simulator:
    """Call ``advance`` once per step. ``cue`` may be called in between."""

    def __init__(self, scenario: Scenario) -> None:
        self.world = World(scenario)
        self.steps = round(scenario.duration_s / scenario.step_s)
        self._scenario = scenario
        self._sensors = scenario.sensors
        self._models = {s.id: _make_sensor(scenario, self.world, s) for s in scenario.sensors}
        self._latency = {
            s.id: stream(scenario.seed, "sensor", s.id, "latency") for s in scenario.sensors
        }
        self._in_transit: list[tuple[float, str, int, SensorReport]] = []
        self._step = -1

    @property
    def time(self) -> float:
        # Counted in whole steps, so long runs do not accumulate rounding error.
        return self._step * self._scenario.step_s

    def cue(self, cue: Cue) -> None:
        """Point a camera. Ignored by sensors that cannot be pointed."""
        model = self._models[cue.sensor_id]
        if isinstance(model, CameraSensor):
            model.cue(cue)

    def advance(self) -> list[SensorReport]:
        """Move one step and return the reports that have now arrived, in arrival order.

        Reports still in transit when the scenario ends are never delivered.
        """
        self._step += 1
        now = self.time
        for sensor in self._sensors:
            if self._step % round(sensor.period_s / self._scenario.step_s) == 0:
                report = self._fire(sensor, now)
                heapq.heappush(
                    self._in_transit, (report.status.arrived_at, sensor.id, self._step, report)
                )
        arrived = []
        while self._in_transit and self._in_transit[0][0] <= now:
            arrived.append(heapq.heappop(self._in_transit)[3])
        return arrived

    def _fire(self, sensor: Sensor, now: float) -> SensorReport:
        delay = sensor.latency_s
        jitter = sensor.latency_jitter_s * float(self._latency[sensor.id].random())
        arrival = now + delay + jitter
        plots = self._models[sensor.id].scan(now, arrival)
        status = SensorStatus(
            sensor_id=sensor.id,
            sensor_kind=sensor.kind,
            measured_at=now,
            arrived_at=arrival,
            health=SensorHealth.OK,
            coverage_m=sensor.coverage_m,
        )
        return SensorReport(status, tuple(plots))
