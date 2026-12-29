"""Long radar dwells: staring at one track to see its rotors or wings (SRS-SEN-03, SEN-07)."""

import math
from collections.abc import Sequence

import numpy as np

from cuas.contracts import DwellRequest, SensorKind, Signature
from cuas.geometry import observe, wrap_angle
from cuas.rng import stream
from cuas.scenario import Radar, RadarModel, Scenario, Sensor
from cuas.sim.echo import relative
from cuas.sim.signal import signature_power, synthesise
from cuas.sim.weather import radar_rain_loss_db_per_km
from cuas.sim.world import World

RANGE_GATE_M = 10.0  # how far from the tracked range an echo is still included


def allocate_dwells(
    sensor: Sensor, radar: Radar, requests: Sequence[DwellRequest]
) -> list[DwellRequest]:
    """Grant dwells in the time each panel has left after searching.

    Highest priority first within each panel; ties go to the older track.
    """
    spare = sensor.period_s - radar.search_time_s
    capacity = max(0, math.floor(spare / radar.track_dwell_s + 1e-9))
    used = [0, 0, 0, 0]
    granted = []
    for request in sorted(requests, key=lambda q: (-q.priority, q.track_id)):
        x, y = request.state[0] - sensor.position[0], request.state[1] - sensor.position[1]
        panel = int((math.atan2(x, y) % (2 * math.pi)) // (math.pi / 2)) % 4
        if used[panel] < capacity:
            used[panel] += 1
            granted.append(request)
    return granted


class DwellingRadar:
    """Carries out long dwells for one radar, once per search period."""

    def __init__(self, scenario: Scenario, world: World, sensor: Sensor) -> None:
        if sensor.radar is None:
            raise ValueError(f"sensor '{sensor.id}' is not a radar")
        self._world, self._sensor, self._radar = world, sensor, sensor.radar
        self._rng = stream(scenario.seed, "sensor", sensor.id, "dwell")
        self._next = 0.0

    def dwell(
        self, requests: Sequence[DwellRequest], measured_at: float, arrived_at: float
    ) -> list[Signature]:
        """Nothing is granted until a full period has passed since the last dwells."""
        if measured_at < self._next - 1e-9:
            return []
        self._next = measured_at + self._sensor.period_s
        granted = allocate_dwells(self._sensor, self._radar, requests)
        return [self._stare(request, measured_at, arrived_at) for request in granted]

    def _stare(self, request: DwellRequest, measured_at: float, arrived_at: float) -> Signature:
        r = self._radar
        ahead = measured_at - request.time
        x, y, z, vx, vy, vz = request.state
        aim = (x + vx * ahead, y + vy * ahead, z + vz * ahead, vx, vy, vz)
        expected = observe(*relative(self._sensor, aim)[:2])
        pulses = round(r.track_dwell_s * r.pulse_rate_hz)
        iq = self._rng.normal(0, math.sqrt(0.5), (pulses, 2)) @ np.array([1, 1j])
        # Everything in the beam at about the right range adds up, whichever object was meant.
        rain = self._world.weather.rain_mm_h  # may change while running
        rain_db_per_km = radar_rain_loss_db_per_km(r.frequency_hz, rain)
        for thing, state in self._world.present(measured_at):
            position, velocity, distance = relative(self._sensor, state)
            if distance < 1 or abs(distance - expected[0]) > RANGE_GATE_M:
                continue
            exact = observe(position, velocity)
            if (
                abs(wrap_angle(exact[1] - expected[1])) > math.radians(r.azimuth_beam_deg) / 2
                or abs(exact[2] - expected[2]) > math.radians(r.elevation_beam_deg) / 2
                or self._world.hidden(self._sensor.position, state)
            ):
                continue
            echo = synthesise(
                r,
                thing.platform,
                thing.rcs_m2,
                position,
                velocity,
                r.track_dwell_s,
                self._rng,
                noise=False,
                shape=thing.shape,
            )
            iq += echo * 10 ** (-rain_db_per_km * distance / 1000 / 10)
        velocities, power = signature_power(r, iq, float(expected[3]))
        return Signature(
            sensor_id=self._sensor.id,
            track_id=request.track_id,
            measured_at=measured_at,
            arrived_at=arrived_at,
            velocity=velocities,
            power_db=power,
        )


def make_dwelling_radar(scenario: Scenario, world: World, sensor: Sensor) -> DwellingRadar | None:
    """None for a sensor that has no such mode."""
    if sensor.kind is not SensorKind.RADAR or sensor.radar is None:
        return None
    if sensor.radar.model is RadarModel.IDEAL:
        return None
    return DwellingRadar(scenario, world, sensor)
