"""Conversion between site coordinates and what a sensor measures.

Site coordinates are metres East, North, Up. Shared by the simulator and the
tracker, so it is tested against hand-worked cases rather than against itself.
Functions accept a single vector or any stack of vectors in the last axis.
"""

import numpy as np
from numpy.typing import NDArray

Array = NDArray[np.float64]


def wrap_angle[T: (float, Array)](angle: T) -> T:
    """Map an angle in radians onto [-pi, pi)."""
    return (angle + np.pi) % (2 * np.pi) - np.pi


def observe(position: Array, velocity: Array) -> Array:
    """Range, azimuth, elevation and radial velocity of points relative to the sensor."""
    x, y, z = np.moveaxis(position, -1, 0)
    distance = np.linalg.norm(position, axis=-1)
    if np.any(distance == 0):
        raise ValueError("a point at the sensor itself has no direction")
    return np.stack(
        [
            distance,
            np.arctan2(x, y),
            np.arctan2(z, np.hypot(x, y)),
            np.sum(position * velocity, axis=-1) / distance,
        ],
        axis=-1,
    )


def direction(azimuth: float, elevation: float) -> Array:
    """Unit vector pointing along an azimuth and elevation."""
    return np.array(
        [
            np.cos(elevation) * np.sin(azimuth),
            np.cos(elevation) * np.cos(azimuth),
            np.sin(elevation),
        ]
    )
