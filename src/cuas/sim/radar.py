"""Idealised radar: sees everything in range, with noise but no misses or false alarms.

Phase 2 replaces perfect detection with the radar equation, clutter and the
Doppler notch. Until then results say nothing about detection performance.
"""

import math

import numpy as np

from cuas.contracts import Plot, SensorKind
from cuas.geometry import observe, wrap_angle
from cuas.rng import stream
from cuas.scenario import Scenario, Sensor
from cuas.sim.motion import world_at


class IdealRadar:
    def __init__(self, scenario: Scenario, sensor: Sensor) -> None:
        accuracy = sensor.radar_accuracy
        if accuracy is None:
            raise ValueError(f"sensor '{sensor.id}' is not a radar")
        self._scenario = scenario
        self._sensor = sensor
        self._sigma = np.array(
            [
                accuracy.range_m,
                math.radians(accuracy.azimuth_deg),
                math.radians(accuracy.elevation_deg),
                accuracy.radial_velocity_mps,
            ]
        )
        covariance = np.diag(self._sigma**2)
        self._covariance = tuple(tuple(row) for row in covariance.tolist())
        self._noise = {
            t.id: stream(scenario.seed, "sensor", sensor.id, "measurement", t.id)
            for t in scenario.targets
        }

    def scan(self, measured_at: float, arrived_at: float) -> list[Plot]:
        # Every target's noise is drawn on every scan, seen or not, so one target
        # entering or leaving coverage never shifts the noise of a later scan.
        noise = {name: rng.normal(0.0, self._sigma) for name, rng in self._noise.items()}
        plots = []
        for truth in world_at(self._scenario, measured_at):
            position = np.array(truth.state[:3]) - np.array(self._sensor.position)
            if not 1.0 <= np.linalg.norm(position) <= self._sensor.coverage_m:
                continue
            measured = observe(position, np.array(truth.state[3:])) + noise[truth.target_id]
            measured[1] = wrap_angle(measured[1])
            plots.append(
                Plot(
                    sensor_id=self._sensor.id,
                    sensor_kind=SensorKind.RADAR,
                    measured_at=measured_at,
                    arrived_at=arrived_at,
                    measurement=tuple(measured.tolist()),
                    covariance=self._covariance,
                )
            )
        # Scenario order would reveal which plot belongs to which target.
        return sorted(plots, key=lambda plot: plot.measurement)
