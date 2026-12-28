"""Conversion between site coordinates and what a sensor measures.

Site coordinates are metres East, North, Up. Shared by the simulator and the
tracker, so it is tested against hand-worked cases rather than against itself.
"""

import math

import numpy as np
from numpy.typing import NDArray

Array = NDArray[np.float64]


def wrap_angle(angle: float) -> float:
    """Map an angle in radians onto [-pi, pi)."""
    return (angle + math.pi) % (2 * math.pi) - math.pi


def observe(position: Array, velocity: Array) -> Array:
    """Range, azimuth, elevation and radial velocity of a point relative to the sensor."""
    x, y, z = position
    distance = float(np.linalg.norm(position))
    if distance == 0:
        raise ValueError("a point at the sensor itself has no direction")
    return np.array(
        [
            distance,
            math.atan2(x, y),
            math.atan2(z, math.hypot(x, y)),
            float(position @ velocity) / distance,
        ]
    )


def direction(azimuth: float, elevation: float) -> Array:
    """Unit vector pointing along an azimuth and elevation."""
    return np.array(
        [
            math.cos(elevation) * math.sin(azimuth),
            math.cos(elevation) * math.cos(azimuth),
            math.sin(elevation),
        ]
    )
