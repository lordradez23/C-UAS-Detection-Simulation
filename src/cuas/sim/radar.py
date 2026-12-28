"""Measurement-level (L1) radar models: what the radar reports, not its raw signal.

``PhysicalRadar`` is checked against closed-form theory and against the
signal-level model in ``cuas.sim.signal``.

Simplifications, beyond those in SRS section 2.4: every beam in a scan is taken at
the same instant, multipath is ignored, and a hovering drone's rotors do not
rescue it from the Doppler notch.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

import numpy as np

from cuas.contracts import Plot, SensorKind
from cuas.geometry import Array, observe, wrap_angle
from cuas.rng import stream
from cuas.scenario import Radar, RadarModel, Scenario, Sensor
from cuas.sim.motion import world_at
from cuas.sim.radar_equation import detection_threshold, mean_snr


class RadarSensor(Protocol):
    def scan(self, measured_at: float, arrived_at: float) -> list[Plot]: ...


@dataclass(frozen=True)
class Echo:
    """A detection before conversion to a message."""

    measurement: Array
    sigma: Array
    snr: float | None


def _settings(sensor: Sensor) -> Radar:
    if sensor.radar is None:
        raise ValueError(f"sensor '{sensor.id}' is not a radar")
    return sensor.radar


def error_floor(radar: Radar) -> Array:
    return np.array(
        [
            radar.range_floor_m,
            math.radians(radar.azimuth_floor_deg),
            math.radians(radar.elevation_floor_deg),
            radar.velocity_floor_mps,
        ]
    )


def measurement_sigma(radar: Radar, snr: float) -> Array:
    """Standard deviation of each measurement: resolution over root SNR, plus the floor.

    1.6 is the usual monopulse slope. 0.55 is the matched-filter bound for a flat
    band (range) and a uniform dwell (velocity).
    """
    root = math.sqrt(2 * snr)
    thermal = np.array(
        [
            0.55 * radar.range_resolution_m / root,
            math.radians(radar.azimuth_beam_deg) / (1.6 * root),
            math.radians(radar.elevation_beam_deg) / (1.6 * root),
            0.55 * radar.velocity_resolution_mps / root,
        ]
    )
    return np.hypot(thermal, error_floor(radar))


def _to_plots(
    echoes: Sequence[Echo], sensor: Sensor, measured_at: float, arrived_at: float
) -> list[Plot]:
    plots = []
    for echo in echoes:
        measurement = echo.measurement.copy()
        measurement[1] = wrap_angle(measurement[1])
        plots.append(
            Plot(
                sensor_id=sensor.id,
                sensor_kind=SensorKind.RADAR,
                measured_at=measured_at,
                arrived_at=arrived_at,
                measurement=tuple(measurement.tolist()),
                covariance=tuple(tuple(row) for row in np.diag(echo.sigma**2).tolist()),
                snr_db=None if echo.snr is None else 10 * math.log10(echo.snr),
            )
        )
    # Any other order would reveal which plots belong to real targets.
    return sorted(plots, key=lambda plot: plot.measurement)


class IdealRadar:
    """Sees every target in range, with noise at the error floor and no false alarms."""

    def __init__(self, scenario: Scenario, sensor: Sensor) -> None:
        self._scenario = scenario
        self._sensor = sensor
        self._sigma = error_floor(_settings(sensor))
        self._noise = {
            t.id: stream(scenario.seed, "sensor", sensor.id, "measurement", t.id)
            for t in scenario.targets
        }

    def scan(self, measured_at: float, arrived_at: float) -> list[Plot]:
        # Noise is drawn for every target on every scan, seen or not, so that one
        # target entering or leaving coverage never shifts later noise.
        noise = {name: rng.normal(0.0, self._sigma) for name, rng in self._noise.items()}
        echoes = []
        for truth in world_at(self._scenario, measured_at):
            position = np.array(truth.state[:3]) - np.array(self._sensor.position)
            if not 1.0 <= np.linalg.norm(position) <= self._sensor.coverage_m:
                continue
            measured = observe(position, np.array(truth.state[3:])) + noise[truth.target_id]
            echoes.append(Echo(measured, self._sigma, None))
        return _to_plots(echoes, self._sensor, measured_at, arrived_at)


class PhysicalRadar:
    """Detections follow the radar equation; noise and clutter add false ones."""

    def __init__(self, scenario: Scenario, sensor: Sensor) -> None:
        self._scenario = scenario
        self._sensor = sensor
        self._radar = radar = _settings(sensor)
        self._threshold = detection_threshold(radar.false_alarm_probability)
        self._targets = {t.id: t for t in scenario.targets}
        self._echo_noise = {
            t.id: stream(scenario.seed, "sensor", sensor.id, "echo", t.id) for t in scenario.targets
        }
        self._false_alarms = stream(scenario.seed, "sensor", sensor.id, "false alarms")
        self._clutter = stream(scenario.seed, "sensor", sensor.id, "clutter")
        sites = stream(scenario.seed, "sensor", sensor.id, "clutter sites")
        n = radar.clutter_points
        reach = min(radar.clutter_range_m, sensor.coverage_m)
        # Square root spreads the sites evenly over ground area.
        self._clutter_sites = np.column_stack(
            [
                np.maximum(reach * np.sqrt(sites.random(n)), 50.0),
                sites.uniform(-np.pi, np.pi, n),
                np.radians(sites.uniform(0.0, 1.0, n)),
            ]
        )

    @property
    def false_alarms_per_scan(self) -> float:
        """Expected plots from thermal noise: resolution cells times Pfa, less the notch."""
        r = self._radar
        cells = (
            self._sensor.coverage_m
            / r.range_resolution_m
            * r.pulse_rate_hz
            * r.search_dwell_s
            * r.beams_per_panel
            * 4
        )
        passed = max(0.0, 1 - r.notch_mps / r.max_speed_mps)
        return cells * r.false_alarm_probability * passed

    def scan(self, measured_at: float, arrived_at: float) -> list[Plot]:
        echoes = self.target_echoes(measured_at) + self._noise_echoes() + self._clutter_echoes()
        return _to_plots(echoes, self._sensor, measured_at, arrived_at)

    def target_echoes(self, time: float) -> list[Echo]:
        # Drawn for every target on every scan, for the reason given in IdealRadar.
        draws = {
            name: (rng.exponential(), rng.normal(size=4)) for name, rng in self._echo_noise.items()
        }
        r = self._radar
        found: list[tuple[float, Array, Array]] = []
        for truth in world_at(self._scenario, time):
            position = np.array(truth.state[:3]) - np.array(self._sensor.position)
            distance = float(np.linalg.norm(position))
            if not 1.0 <= distance <= self._sensor.coverage_m:
                continue
            exact = observe(position, np.array(truth.state[3:]))
            if not 0 <= exact[2] <= math.radians(r.elevation_max_deg):
                continue
            if abs(exact[3]) < r.notch_mps:
                continue
            rcs = self._targets[truth.target_id].mean_rcs_m2
            fade, errors = draws[truth.target_id]
            # A Swerling 1 echo plus noise has exponentially distributed power.
            power = fade * (1 + mean_snr(r, distance, rcs, r.search_dwell_s))
            if power > self._threshold:
                found.append((power, exact, errors))

        # Targets in the same resolution cell merge into the strongest echo.
        cell = np.array(
            [
                r.range_resolution_m,
                math.radians(r.azimuth_beam_deg),
                math.radians(r.elevation_beam_deg),
                r.velocity_resolution_mps,
            ]
        )
        kept: list[tuple[float, Array, Array]] = []
        for echo in sorted(found, key=lambda e: -e[0]):
            if not any(self._same_cell(echo[1], other[1], cell) for other in kept):
                kept.append(echo)

        echoes = []
        for power, exact, errors in kept:
            sigma = measurement_sigma(r, power - 1)
            echoes.append(Echo(exact + errors * sigma, sigma, power - 1))
        return echoes

    @staticmethod
    def _same_cell(a: Array, b: Array, cell: Array) -> bool:
        difference = a - b
        difference[1] = wrap_angle(difference[1])
        return bool(np.all(np.abs(difference) < cell))

    def _noise_echoes(self) -> list[Echo]:
        r, rng = self._radar, self._false_alarms
        n = int(rng.poisson(self.false_alarms_per_scan))
        speed = rng.uniform(r.notch_mps, r.max_speed_mps, n) * rng.choice([-1.0, 1.0], n)
        measurements = np.column_stack(
            [
                rng.uniform(1.0, self._sensor.coverage_m, n),
                rng.uniform(-np.pi, np.pi, n),
                rng.uniform(0.0, math.radians(r.elevation_max_deg), n),
                speed,
            ]
        )
        # Noise that crosses the threshold exceeds it by an exponential amount.
        return self._false_echoes(measurements, self._threshold + rng.exponential(size=n))

    def _clutter_echoes(self) -> list[Echo]:
        r, rng = self._radar, self._clutter
        n = len(self._clutter_sites)
        speed = rng.normal(0.0, r.clutter_speed_sigma_mps, n)
        power = self._threshold * (1 + rng.exponential(size=n))
        jitter = rng.normal(size=(n, 4))
        moving = np.abs(speed) >= r.notch_mps
        measurements = np.column_stack([self._clutter_sites, speed])
        measurements += jitter * error_floor(r)
        measurements[:, 3] = speed
        return self._false_echoes(measurements[moving], power[moving])

    def _false_echoes(self, measurements: Array, power: Array) -> list[Echo]:
        return [
            Echo(measurement, measurement_sigma(self._radar, p - 1), p - 1)
            for measurement, p in zip(measurements, power.tolist(), strict=True)
        ]


def make_radar(scenario: Scenario, sensor: Sensor) -> RadarSensor:
    ideal = _settings(sensor).model is RadarModel.IDEAL
    return IdealRadar(scenario, sensor) if ideal else PhysicalRadar(scenario, sensor)


@dataclass(frozen=True)
class DwellRequest:
    """A request to stare at one track for long enough to see rotors or wingbeats."""

    track_id: int
    azimuth: float
    priority: float


def allocate_dwells(
    radar: Radar, period_s: float, requests: Sequence[DwellRequest]
) -> list[DwellRequest]:
    """Grant long dwells in the time each panel has left after searching (SRS-SEN-03).

    Highest priority first within each panel; ties go to the older track.
    """
    spare = period_s - radar.search_time_s
    capacity = max(0, math.floor(spare / radar.track_dwell_s + 1e-9))
    used = [0, 0, 0, 0]
    granted = []
    for request in sorted(requests, key=lambda q: (-q.priority, q.track_id)):
        panel = int((request.azimuth % (2 * math.pi)) // (math.pi / 2)) % 4
        if used[panel] < capacity:
            used[panel] += 1
            granted.append(request)
    return granted
