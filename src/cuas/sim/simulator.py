"""Runs the world and its sensors forward, one time step at a time."""

import heapq
import math
from collections.abc import Sequence
from dataclasses import dataclass

from cuas.contracts import (
    Cue,
    DwellRequest,
    Plot,
    SensorHealth,
    SensorKind,
    SensorStatus,
    Signature,
)
from cuas.geometry import wrap_angle
from cuas.rng import stream
from cuas.scenario import Fault, Scenario, Sensor
from cuas.sim.acoustic import AcousticSensor
from cuas.sim.camera import CameraSensor
from cuas.sim.dwell import make_dwelling_radar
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
    """Call ``advance`` once per step. ``cue`` and ``inject`` may be called in between."""

    def __init__(self, scenario: Scenario) -> None:
        self.world = World(scenario)
        self.steps = round(scenario.duration_s / scenario.step_s)
        self._scenario = scenario
        self._sensors = scenario.sensors
        self._models = {s.id: _make_sensor(scenario, self.world, s) for s in scenario.sensors}
        self._dwelling = {
            s.id: radar
            for s in scenario.sensors
            if (radar := make_dwelling_radar(scenario, self.world, s)) is not None
        }
        self._signatures: list[Signature] = []
        self._faults = list(scenario.faults)
        self._latency = {
            s.id: stream(scenario.seed, "sensor", s.id, "latency") for s in scenario.sensors
        }
        self._losses = {
            s.id: stream(scenario.seed, "sensor", s.id, "fault") for s in scenario.sensors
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

    def dwell(self, requests: Sequence[DwellRequest]) -> None:
        """Ask radars for long dwells now. Collect the results later with ``signatures``.

        Each radar grants only what fits in the time its search leaves over. A failed
        radar, or one that has just dwelt, grants nothing.
        """
        for sensor in self._sensors:
            radar = self._dwelling.get(sensor.id)
            wanted = [q for q in requests if q.sensor_id == sensor.id]
            faults = [f for f in self._faults if f.sensor == sensor.id and f.active(self.time)]
            if radar is None or not wanted or any(f.failed for f in faults):
                continue
            delay = sensor.latency_s + sum(f.extra_latency_s for f in faults)
            self._signatures += radar.dwell(wanted, self.time, self.time + delay)

    def signatures(self) -> list[Signature]:
        """Results of long dwells that have arrived since the last call."""
        arrived = [s for s in self._signatures if s.arrived_at <= self.time]
        self._signatures = [s for s in self._signatures if s.arrived_at > self.time]
        return arrived

    def inject(self, fault: Fault) -> None:
        """Add a fault while running, for example from the operator console."""
        if fault.sensor not in self._models:
            raise ValueError(f"no sensor is called '{fault.sensor}'")
        self._faults.append(fault)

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
        faults = [f for f in self._faults if f.sensor == sensor.id and f.active(now)]
        delay = sensor.latency_s + sum(f.extra_latency_s for f in faults)
        jitter = sensor.latency_jitter_s * float(self._latency[sensor.id].random())
        arrival = now + delay + jitter
        failed = any(f.failed for f in faults)
        # A failed sensor still scans, unheard, so its noise is unchanged after recovery.
        plots = self._models[sensor.id].scan(now, arrival)
        model = self._models[sensor.id]
        pointing = (model.azimuth, model.elevation) if isinstance(model, CameraSensor) else None
        for fault in faults:
            plots = self._spoil(plots, fault)
        status = SensorStatus(
            sensor_id=sensor.id,
            sensor_kind=sensor.kind,
            measured_at=now,
            arrived_at=arrival,
            health=SensorHealth.FAILED if failed else SensorHealth.OK,
            coverage_m=sensor.coverage_m,
            pointing=pointing,
        )
        return SensorReport(status, () if failed else tuple(plots))

    def _spoil(self, plots: list[Plot], fault: Fault) -> list[Plot]:
        if fault.drop_fraction:
            kept = self._losses[fault.sensor].random(len(plots)) >= fault.drop_fraction
            plots = [plot for plot, keep in zip(plots, kept, strict=True) if keep]
        if fault.azimuth_bias_deg:
            plots = [_turned(plot, math.radians(fault.azimuth_bias_deg)) for plot in plots]
        return plots


def _turned(plot: Plot, angle: float) -> Plot:
    axis = 1 if plot.sensor_kind is SensorKind.RADAR else 0
    values = list(plot.measurement)
    values[axis] = wrap_angle(values[axis] + angle)
    return plot.model_copy(update={"measurement": tuple(values)})
