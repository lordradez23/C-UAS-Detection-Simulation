"""Turning a sensor's detections into messages, the same way for every sensor."""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

import numpy as np

from cuas.contracts import Plot
from cuas.geometry import Array, wrap_angle
from cuas.scenario import Sensor
from cuas.sim.world import State


class SensorModel(Protocol):
    def scan(self, measured_at: float, arrived_at: float) -> list[Plot]: ...


@dataclass(frozen=True)
class Echo:
    """A detection before conversion to a message."""

    measurement: Array
    sigma: Array
    snr: float | None = None  # power ratio, not decibels


def relative(sensor: Sensor, state: State) -> tuple[Array, Array, float]:
    """Position and velocity relative to a sensor, and distance from it."""
    position = np.array(state[:3]) - np.array(sensor.position)
    return position, np.array(state[3:]), float(np.linalg.norm(position))


def normal_cdf(value: float) -> float:
    return 0.5 * (1 + math.erf(value / math.sqrt(2)))


def bearing_sigma(beam_deg: float, floor_deg: float, snr_db: float) -> float:
    """Direction error in radians: beamwidth over root SNR, plus a fixed floor."""
    thermal = beam_deg / (1.6 * math.sqrt(2 * 10 ** (snr_db / 10)))
    return math.radians(math.hypot(thermal, floor_deg))


def to_plots(
    echoes: Sequence[Echo],
    sensor: Sensor,
    measured_at: float,
    arrived_at: float,
    azimuth_axis: int = 0,
) -> list[Plot]:
    plots = []
    for echo in echoes:
        measurement = echo.measurement.copy()
        measurement[azimuth_axis] = wrap_angle(measurement[azimuth_axis])
        plots.append(
            Plot(
                sensor_id=sensor.id,
                sensor_kind=sensor.kind,
                measured_at=measured_at,
                arrived_at=arrived_at,
                measurement=tuple(measurement.tolist()),
                covariance=tuple(tuple(row) for row in np.diag(echo.sigma**2).tolist()),
                snr_db=None if echo.snr is None else 10 * math.log10(echo.snr),
            )
        )
    # Any other order would reveal which plots belong to real targets.
    return sorted(plots, key=lambda plot: plot.measurement)
