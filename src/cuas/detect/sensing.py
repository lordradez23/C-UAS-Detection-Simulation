"""What the tracker believes about each kind of sensor.

For every sensor it needs three things: what a target at a given state would look like,
how likely the sensor is to detect it, and how densely false plots occur. A new kind of
sensor needs a class here and nothing else (SRS-NFR-08).

These beliefs are separate from the simulator on purpose. They assume a small
multirotor in clear air over open ground, so they are wrong whenever that is not so,
as a real tracker's would be.
"""

import math
from dataclasses import dataclass
from typing import Protocol

import numpy as np
from scipy.special import ndtr

from cuas.contracts import SensorKind, SensorSite
from cuas.detect.ekf import radar_jacobian
from cuas.geometry import Array, observe

SPEED_OF_SOUND = 343.0
MAX_PD = 0.95  # never certain, or one miss would delete a track


@dataclass(frozen=True)
class View:
    """How targets should appear to one sensor. Leading axes are any stack of targets."""

    distance: Array
    expected: Array  # (..., d) predicted measurement
    jacobian: Array  # (..., d, 6)
    spread: Array  # (..., d, d) uncertainty of the prediction in measurement terms


class Belief(Protocol):
    azimuth_axis: int
    can_start_tracks: bool
    through_obstacles: float  # share of detection probability left behind terrain

    def view(self, mean: Array, covariance: Array) -> View: ...
    def detection_probability(self, view: View, pointing: tuple[float, float] | None) -> Array: ...
    def false_density(self, measurements: Array, pointing: tuple[float, float] | None) -> Array:
        """False plots per scan per unit of measurement space, at each measurement."""
        ...


def _between(low: float, high: float, mean: Array, sigma: Array) -> Array:
    """Chance that a normal variable lies in an interval."""
    return np.asarray(ndtr((high - mean) / sigma) - ndtr((low - mean) / sigma), dtype=np.float64)


class _Geometry:
    """Predicts measurements as a subset of range, azimuth, elevation, radial velocity."""

    axes: tuple[int, ...]
    can_start_tracks = False
    through_obstacles = 0.02  # not zero, as the target may be nearer the edge than it seems

    def __init__(self, site: SensorSite) -> None:
        self._position = np.array(site.position)
        self._coverage = site.coverage_m
        self.azimuth_axis = self.axes.index(1)

    def view(self, mean: Array, covariance: Array) -> View:
        position, velocity = mean[..., :3] - self._position, mean[..., 3:]
        everything = observe(position, velocity)
        axes = list(self.axes)
        jacobian = radar_jacobian(position, velocity)[..., axes, :]
        return self._finish(everything[..., 0], everything[..., axes], jacobian, covariance)

    @staticmethod
    def _finish(distance: Array, expected: Array, jacobian: Array, covariance: Array) -> View:
        spread = jacobian @ covariance @ np.swapaxes(jacobian, -1, -2)
        return View(distance, expected, jacobian, spread)

    def _covered(self, view: View) -> Array:
        return np.asarray(view.distance <= self._coverage, dtype=np.float64)


class RadarBelief(_Geometry):
    axes = (0, 1, 2, 3)
    can_start_tracks = True

    _SNR_AT_3_KM = 39.8  # 16 dB for 0.01 m^2
    _FALSE_ALARM = 1e-6
    _NOTCH = 2.0
    _MAX_ELEVATION = math.radians(30)
    _NOISE_PLOTS = 28.0  # per scan, spread over everything
    _MAX_SPEED = 80.0
    # Wind-blown vegetation: one plot per scan, but all near the ground, close and slow.
    _CLUTTER_PLOTS = 1.0
    _CLUTTER_RANGE = 2000.0
    _CLUTTER_ELEVATION = math.radians(2)
    _CLUTTER_SPEED = 4.0

    def detection_probability(self, view: View, pointing: tuple[float, float] | None) -> Array:
        snr = self._SNR_AT_3_KM * (3000 / view.distance) ** 4
        fluctuating = self._FALSE_ALARM ** (1 / (1 + snr))
        speed, sigma = view.expected[..., 3], np.sqrt(view.spread[..., 3, 3])
        moving = 1 - _between(-self._NOTCH, self._NOTCH, speed, sigma)
        elevation = view.expected[..., 2]
        inside = (elevation >= 0) & (elevation <= self._MAX_ELEVATION)
        return np.minimum(fluctuating * moving * inside * self._covered(view), MAX_PD)

    def false_density(self, measurements: Array, pointing: tuple[float, float] | None) -> Array:
        volume = self._coverage * 2 * np.pi * self._MAX_ELEVATION * 2 * self._MAX_SPEED
        distance, _, elevation, speed = measurements.T
        leafy = (
            (distance < self._CLUTTER_RANGE)
            & (elevation < self._CLUTTER_ELEVATION)
            & (np.abs(speed) < self._CLUTTER_SPEED)
        )
        slow = 2 * (self._CLUTTER_SPEED - self._NOTCH)
        clutter_volume = self._CLUTTER_RANGE * 2 * np.pi * self._CLUTTER_ELEVATION * slow
        return np.asarray(
            self._NOISE_PLOTS / volume + leafy * self._CLUTTER_PLOTS / clutter_volume,
            dtype=np.float64,
        )


class RfBelief(_Geometry):
    axes = (1,)
    through_obstacles = 0.3

    # Background transmitters, plus drones transmitting that are not yet tracked.
    _FALSE_PLOTS = 0.06 + 0.2

    def detection_probability(self, view: View, pointing: tuple[float, float] | None) -> Array:
        snr_db = 9.8 - 20 * np.log10(view.distance / 5000)
        return np.minimum(ndtr((snr_db - 6) / 4) * self._covered(view), MAX_PD)

    def false_density(self, measurements: Array, pointing: tuple[float, float] | None) -> Array:
        return np.full(len(measurements), self._FALSE_PLOTS / (2 * np.pi))


class AcousticBelief(_Geometry):
    axes = (1, 2)
    through_obstacles = 0.3

    _FALSE_PLOTS = 0.005 + 0.02

    def view(self, mean: Array, covariance: Array) -> View:
        """Sound shows where the target was when it made the sound, so look back in time."""
        position, velocity = mean[..., :3] - self._position, mean[..., 3:]
        distance = np.linalg.norm(position, axis=-1)
        delay = np.minimum(distance, self._coverage) / SPEED_OF_SOUND
        earlier = position - velocity * delay[..., None]
        axes = list(self.axes)
        everything = observe(earlier, velocity)
        jacobian = radar_jacobian(earlier, velocity)[..., axes, :]
        jacobian[..., 3:] = -delay[..., None, None] * jacobian[..., :3]
        return self._finish(everything[..., 0], everything[..., axes], jacobian, covariance)

    def detection_probability(self, view: View, pointing: tuple[float, float] | None) -> Array:
        distance = view.distance
        snr_db = 75 - 20 * np.log10(distance) - 0.005 * distance - 45 + 24
        return np.minimum(ndtr((snr_db - 6) / 3) * self._covered(view), MAX_PD)

    def false_density(self, measurements: Array, pointing: tuple[float, float] | None) -> Array:
        return np.full(len(measurements), self._FALSE_PLOTS / (2 * np.pi * np.pi / 2))


class CameraBelief(_Geometry):
    axes = (1, 2)

    _HALF_WIDTH = math.radians(1.0)
    _HALF_HEIGHT = _HALF_WIDTH * 9 / 16
    _FALSE_PLOTS = 0.001 + 0.02

    def detection_probability(self, view: View, pointing: tuple[float, float] | None) -> Array:
        if pointing is None:
            return np.zeros_like(view.distance)
        visible = self._channel(19250 / view.distance * np.exp(-3.912 * view.distance / 10_000))
        thermal = self._channel(6420 / view.distance * np.exp(-1.304 * view.distance / 10_000))
        elevation = view.expected[..., 1]
        shrink = np.cos(elevation)
        across = np.remainder(view.expected[..., 0] - pointing[0] + np.pi, 2 * np.pi) - np.pi
        sigma = np.sqrt(np.diagonal(view.spread, axis1=-2, axis2=-1))
        in_view = _between(
            -self._HALF_WIDTH, self._HALF_WIDTH, across * shrink, sigma[..., 0] * shrink
        ) * _between(-self._HALF_HEIGHT, self._HALF_HEIGHT, elevation - pointing[1], sigma[..., 1])
        seen = 1 - (1 - visible) * (1 - thermal)
        return np.minimum(seen * in_view * self._covered(view), MAX_PD)

    @staticmethod
    def _channel(pixels: Array) -> Array:
        odds = (pixels / 8) ** 4
        return np.asarray(odds / (1 + odds), dtype=np.float64)

    def false_density(self, measurements: Array, pointing: tuple[float, float] | None) -> Array:
        area = 4 * self._HALF_WIDTH * self._HALF_HEIGHT
        return np.full(len(measurements), self._FALSE_PLOTS / area)


BELIEFS: dict[SensorKind, type[_Geometry]] = {
    SensorKind.RADAR: RadarBelief,
    SensorKind.RF: RfBelief,
    SensorKind.ACOUSTIC: AcousticBelief,
    SensorKind.EO_IR: CameraBelief,
}


def believe(site: SensorSite) -> Belief:
    belief: Belief = BELIEFS[site.sensor_kind](site)  # type: ignore[assignment]
    return belief
