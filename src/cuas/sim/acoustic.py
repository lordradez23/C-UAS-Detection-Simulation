"""Microphone array: hears rotors, late and only from nearby.

A target is heard when its received power, which varies randomly about the value
given by propagation (fading), passes the threshold. The detection probability is
therefore a normal curve in decibels.
"""

import math

import numpy as np

from cuas.contracts import Plot
from cuas.geometry import observe
from cuas.rng import stream
from cuas.scenario import Acoustic, Scenario, Sensor, Weather
from cuas.sim.echo import Echo, bearing_sigma, normal_cdf, relative, to_plots
from cuas.sim.weather import wind_speed
from cuas.sim.world import State, World, WorldObject

SPEED_OF_SOUND = 343.0


def acoustic_snr_db(
    acoustic: Acoustic,
    weather: Weather,
    sound_db: float,
    distance_m: float,
    *,
    hidden: bool = False,
) -> float:
    wind_noise = acoustic.wind_noise_db_per_mps * max(0.0, wind_speed(weather) - 3.0)
    return (
        sound_db
        - 20 * math.log10(distance_m)
        - acoustic.absorption_db_per_m * distance_m
        - (acoustic.obstruction_db if hidden else 0.0)
        - weather.ambient_noise_db
        - wind_noise
        + acoustic.array_gain_db
        + acoustic.harmonic_gain_db
    )


def acoustic_pd(acoustic: Acoustic, snr_db: float) -> float:
    return normal_cdf((snr_db - acoustic.threshold_db) / acoustic.fading_db)


def heard_state(thing: WorldObject, sensor: Sensor, time: float) -> State | None:
    """Where an object was when it made the sound now reaching the sensor."""
    emitted = time
    for _ in range(20):
        state = thing.state_at(emitted)
        if state is None:
            return None
        distance = relative(sensor, state)[2]
        previous, emitted = emitted, time - distance / SPEED_OF_SOUND
        if emitted < 0:
            return None
        if abs(emitted - previous) < 1e-6:
            break
    return thing.state_at(emitted)


class AcousticSensor:
    """Reports the direction sound comes from, which is where the drone used to be."""

    def __init__(self, scenario: Scenario, world: World, sensor: Sensor) -> None:
        if sensor.acoustic is None:
            raise ValueError(f"sensor '{sensor.id}' is not a microphone array")
        self._world, self._sensor, self._acoustic = world, sensor, sensor.acoustic
        self._noise = {
            o.id: stream(scenario.seed, "sensor", sensor.id, "signal", o.id) for o in world.objects
        }
        self._false = stream(scenario.seed, "sensor", sensor.id, "false alarms")

    def scan(self, measured_at: float, arrived_at: float) -> list[Plot]:
        a = self._acoustic
        draws = {name: rng.normal(size=3) for name, rng in self._noise.items()}
        echoes = []
        for thing in self._world.objects:
            state = heard_state(thing, self._sensor, measured_at)
            if state is None:
                continue
            position, velocity, distance = relative(self._sensor, state)
            if not 1 <= distance <= self._sensor.coverage_m:
                continue
            fading, *errors = draws[thing.id]
            weather = self._world.weather
            snr = acoustic_snr_db(a, weather, thing.sound_db, distance) + a.fading_db * fading
            if snr < a.threshold_db:
                continue  # Too faint even in the open, so skip the costlier line-of-sight check.
            if self._world.hidden(self._sensor.position, state):
                snr -= a.obstruction_db
                if snr < a.threshold_db:
                    continue
            sigma = bearing_sigma(a.beam_deg, a.angle_floor_deg, snr)
            angles = observe(position, velocity)[1:3] + np.array(errors) * sigma
            echoes.append(Echo(angles, np.array([sigma, sigma]), 10 ** (snr / 10)))

        chance, azimuth, elevation = self._false.random(3)
        if chance < a.false_alarm_probability:
            sigma = bearing_sigma(a.beam_deg, a.angle_floor_deg, a.threshold_db)
            angles = np.array([(2 * azimuth - 1) * math.pi, elevation * math.pi / 2])
            echoes.append(Echo(angles, np.array([sigma, sigma]), 10 ** (a.threshold_db / 10)))
        return to_plots(echoes, self._sensor, measured_at, arrived_at)
