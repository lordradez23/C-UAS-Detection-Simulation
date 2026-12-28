"""Steerable camera with a visible and a thermal channel.

It sees only a narrow window, so it is useless until another sensor tells it where
to look. The two channels share one mount, and a detection in either counts.
"""

import math

import numpy as np

from cuas.contracts import Cue, Plot
from cuas.geometry import observe, wrap_angle
from cuas.rng import stream
from cuas.scenario import Camera, Scenario, Sensor, Weather
from cuas.sim.echo import Echo, relative, to_plots
from cuas.sim.weather import contrast
from cuas.sim.world import World


def pixels_on_target(camera: Camera, size_m: float, distance_m: float, *, thermal: bool) -> float:
    pixels = camera.thermal_pixels if thermal else camera.visible_pixels
    return size_m / distance_m * pixels / math.radians(camera.field_of_view_deg)


def channel_pd(
    camera: Camera, weather: Weather, size_m: float, distance_m: float, *, thermal: bool
) -> float:
    """Chance of detection in one frame: a logistic curve in the log of effective pixels."""
    effective = pixels_on_target(camera, size_m, distance_m, thermal=thermal) * contrast(
        weather, distance_m, thermal=thermal
    )
    odds = (effective / camera.half_detection_pixels) ** camera.sharpness
    return float(odds / (1 + odds))


def camera_pd(camera: Camera, weather: Weather, size_m: float, distance_m: float) -> float:
    """Chance that either channel detects a target in view, taking them as independent."""
    visible = channel_pd(camera, weather, size_m, distance_m, thermal=False)
    thermal = channel_pd(camera, weather, size_m, distance_m, thermal=True)
    return 1 - (1 - visible) * (1 - thermal)


class CameraSensor:
    def __init__(self, scenario: Scenario, world: World, sensor: Sensor) -> None:
        if sensor.camera is None:
            raise ValueError(f"sensor '{sensor.id}' is not a camera")
        self._world, self._sensor, self._camera = world, sensor, sensor.camera
        self._noise = {
            o.id: stream(scenario.seed, "sensor", sensor.id, "signal", o.id) for o in world.objects
        }
        self._false = stream(scenario.seed, "sensor", sensor.id, "false alarms")
        self._cue: Cue | None = None
        self._moved_at = 0.0
        self.azimuth = 0.0
        self.elevation = 0.0

    def cue(self, cue: Cue) -> None:
        """Follow this position and velocity until told otherwise."""
        self.point(cue.time)  # Finish turning towards the old cue first.
        self._cue = cue

    def point(self, time: float) -> None:
        """Turn towards the cued position as fast as the mount allows."""
        limit = math.radians(self._camera.slew_deg_per_s) * (time - self._moved_at)
        self._moved_at = time
        if self._cue is None:
            return
        x, y, z, vx, vy, vz = self._cue.state
        ahead = time - self._cue.time
        aim = (x + vx * ahead, y + vy * ahead, z + vz * ahead, vx, vy, vz)
        position, velocity, distance = relative(self._sensor, aim)
        if distance < 1:
            return
        _, azimuth, elevation, _ = observe(position, velocity).tolist()
        turn = wrap_angle(azimuth - self.azimuth)
        self.azimuth = wrap_angle(self.azimuth + min(max(turn, -limit), limit))
        self.elevation += min(max(elevation - self.elevation, -limit), limit)

    def scan(self, measured_at: float, arrived_at: float) -> list[Plot]:
        self.point(measured_at)
        c = self._camera
        half_width = math.radians(c.field_of_view_deg) / 2
        half_height = half_width / c.aspect_ratio
        sigma = np.full(2, math.radians(c.angle_floor_deg))
        draws = {name: (rng.random(), rng.normal(size=2)) for name, rng in self._noise.items()}

        echoes = []
        for thing, state in self._world.present(measured_at):
            position, velocity, distance = relative(self._sensor, state)
            if not 1 <= distance <= self._sensor.coverage_m:
                continue
            _, azimuth, elevation, _ = observe(position, velocity).tolist()
            across = wrap_angle(azimuth - self.azimuth) * math.cos(elevation)
            if abs(across) > half_width or abs(elevation - self.elevation) > half_height:
                continue
            chance, errors = draws[thing.id]
            if chance >= camera_pd(c, self._world.weather, thing.size_m, distance):
                continue
            if not self._world.hidden(self._sensor.position, state):
                echoes.append(Echo(np.array([azimuth, elevation]) + errors * sigma, sigma))

        chance, x, y = self._false.random(3)
        if chance < c.false_alarm_probability:
            offset = np.array([(2 * x - 1) * half_width, (2 * y - 1) * half_height])
            echoes.append(Echo(np.array([self.azimuth, self.elevation]) + offset, sigma))
        return to_plots(echoes, self._sensor, measured_at, arrived_at)
