"""Passive radio direction finding: hears drones that transmit, and nothing else.

A target is heard when its received power, which varies randomly about the value
given by propagation (fading), passes the threshold. The detection probability is
therefore a normal curve in decibels.
"""

import math

import numpy as np

from cuas.contracts import Plot
from cuas.geometry import observe
from cuas.rng import stream
from cuas.scenario import SPEED_OF_LIGHT, RemoteId, Rf, Scenario, Sensor
from cuas.sim.echo import Echo, bearing_sigma, normal_cdf, relative, to_plots
from cuas.sim.world import World

THERMAL_NOISE_DBM_HZ = -173.98  # at 290 K


def rf_snr_db(
    rf: Rf | RemoteId, eirp_dbm: float, distance_m: float, *, hidden: bool = False
) -> float:
    path_loss = 20 * math.log10(4 * math.pi * distance_m * rf.frequency_hz / SPEED_OF_LIGHT)
    noise = THERMAL_NOISE_DBM_HZ + 10 * math.log10(rf.bandwidth_hz) + rf.noise_figure_db
    obstruction = rf.obstruction_db if hidden else 0.0
    return eirp_dbm + rf.antenna_gain_db - path_loss - obstruction - noise


def rf_pd(rf: Rf | RemoteId, snr_db: float) -> float:
    return normal_cdf((snr_db - rf.threshold_db) / rf.fading_db)


class RfSensor:
    """Reports the bearing of transmitting drones, and of the odd Wi-Fi router."""

    def __init__(self, scenario: Scenario, world: World, sensor: Sensor) -> None:
        if sensor.rf is None:
            raise ValueError(f"sensor '{sensor.id}' is not a radio receiver")
        self._world, self._sensor, self._rf = world, sensor, sensor.rf
        self._noise = {
            o.id: stream(scenario.seed, "sensor", sensor.id, "signal", o.id) for o in world.objects
        }
        self._background = stream(scenario.seed, "sensor", sensor.id, "background")
        sites = stream(scenario.seed, "sensor", sensor.id, "background sites")
        self._bearings = sites.uniform(-math.pi, math.pi, self._rf.background_emitters)

    def scan(self, measured_at: float, arrived_at: float) -> list[Plot]:
        rf = self._rf
        # Drawn for every object on every report, so that one object never shifts
        # the noise of another or of a later report.
        draws = {name: rng.normal(size=2) for name, rng in self._noise.items()}
        echoes = []
        for thing, state in self._world.present(measured_at):
            position, velocity, distance = relative(self._sensor, state)
            if not thing.emitting_at(measured_at) or not 1 <= distance <= self._sensor.coverage_m:
                continue
            hidden = self._world.hidden(self._sensor.position, state)
            fading, error = draws[thing.id]
            snr = rf_snr_db(rf, thing.eirp_dbm, distance, hidden=hidden) + rf.fading_db * fading
            if snr >= rf.threshold_db:
                sigma = bearing_sigma(rf.beam_deg, rf.bearing_floor_deg, snr)
                azimuth = observe(position, velocity)[1] + error * sigma
                echoes.append(Echo(np.array([azimuth]), np.array([sigma]), 10 ** (snr / 10)))

        heard = self._background.random(len(self._bearings)) < rf.background_probability
        errors = self._background.normal(size=len(self._bearings))
        sigma = bearing_sigma(rf.beam_deg, rf.bearing_floor_deg, rf.threshold_db)
        for azimuth in (self._bearings + errors * sigma)[heard]:
            power = 10 ** (rf.threshold_db / 10)
            echoes.append(Echo(np.array([azimuth]), np.array([sigma]), power))
        return to_plots(echoes, self._sensor, measured_at, arrived_at)
