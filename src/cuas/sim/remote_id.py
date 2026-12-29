"""Receives the identity that a cooperative drone broadcasts about itself.

The message holds what the drone says: an identity and a position. Both may be lies.
The receiver measures one thing independently, the direction the message came from.
"""

import numpy as np

from cuas.contracts import RemoteIdReport
from cuas.geometry import observe, wrap_angle
from cuas.rng import stream
from cuas.scenario import Scenario, Sensor
from cuas.sim.echo import bearing_sigma, relative
from cuas.sim.rf import rf_snr_db
from cuas.sim.world import World


class RemoteIdReceiver:
    def __init__(self, scenario: Scenario, world: World, sensor: Sensor) -> None:
        if sensor.remote_id is None:
            raise ValueError(f"sensor '{sensor.id}' does not receive identities")
        self._world, self._sensor, self._settings = world, sensor, sensor.remote_id
        self._noise, self._error = {}, {}
        scale = np.array(
            [self._settings.horizontal_error_m] * 2 + [self._settings.vertical_error_m]
        )
        for thing in world.objects:
            if thing.broadcast is not None:
                own = stream(scenario.seed, "sensor", sensor.id, "signal", thing.id)
                self._noise[thing.id] = own
                self._error[thing.id] = own.normal(size=3) * scale

    def scan(self, measured_at: float, arrived_at: float) -> list[RemoteIdReport]:
        settings, site = self._settings, self._sensor
        # Drawn for every broadcaster each time, so that none shifts another's noise.
        draws = {name: rng.normal(size=2) for name, rng in self._noise.items()}
        reports = []
        for thing, state in self._world.present(measured_at):
            position, velocity, distance = relative(site, state)
            if thing.broadcast is None or not 1 <= distance <= site.coverage_m:
                continue
            hidden = self._world.hidden(site.position, state)
            fading, error = draws[thing.id]
            snr = rf_snr_db(settings, settings.eirp_dbm, distance, hidden=hidden)
            snr += settings.fading_db * fading
            if snr < settings.threshold_db:
                continue
            sigma = bearing_sigma(settings.beam_deg, settings.bearing_floor_deg, snr)
            claimed = np.array(state[:3]) + self._error[thing.id] + thing.broadcast.offset_m
            reports.append(
                RemoteIdReport(
                    sensor_id=site.id,
                    measured_at=measured_at,
                    arrived_at=arrived_at,
                    claimed_id=thing.broadcast.claimed_id,
                    claimed_position=tuple(claimed.tolist()),
                    claimed_velocity=state[3:],
                    bearing=float(wrap_angle(observe(position, velocity)[1] + error * sigma)),
                    bearing_sigma=sigma,
                )
            )
        # Any other order would reveal which drone is which.
        return sorted(reports, key=lambda report: report.bearing)
