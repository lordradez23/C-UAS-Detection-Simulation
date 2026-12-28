"""Ground shape and buildings, and what they hide."""

import math
from typing import Annotated

import numpy as np
from pydantic import BaseModel, ConfigDict, Field

from cuas.contracts import Vector3
from cuas.geometry import Array

Positive = Annotated[float, Field(gt=0)]

_STEP_M = 10.0  # spacing of the points at which a sight line is checked against the ground


class _Feature(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)


class Hill(_Feature):
    """A smooth, bell-shaped hill."""

    centre: tuple[float, float]
    height_m: Positive
    radius_m: Positive  # height falls to 61% here and 14% at twice this distance


class Building(_Feature):
    """A box aligned with the compass, standing on level ground."""

    centre: tuple[float, float]
    size: tuple[Positive, Positive]  # east-west, north-south
    height_m: Positive


class Terrain(_Feature):
    hills: tuple[Hill, ...] = ()
    buildings: tuple[Building, ...] = ()


def ground_height(terrain: Terrain, x: Array, y: Array) -> Array:
    height = np.zeros(np.broadcast(x, y).shape)
    for hill in terrain.hills:
        squared = (x - hill.centre[0]) ** 2 + (y - hill.centre[1]) ** 2
        height = height + hill.height_m * np.exp(-squared / (2 * hill.radius_m**2))
    return height


def _crosses(building: Building, start: Vector3, end: Vector3) -> bool:
    """Whether a straight line passes through the box (slab method)."""
    low = (
        building.centre[0] - building.size[0] / 2,
        building.centre[1] - building.size[1] / 2,
        0.0,
    )
    high = (
        building.centre[0] + building.size[0] / 2,
        building.centre[1] + building.size[1] / 2,
        building.height_m,
    )
    enter, leave = 0.0, 1.0
    for a, b, near, far in zip(start, end, low, high, strict=True):
        if a == b:
            if not near < a < far:
                return False
            continue
        first, second = sorted(((near - a) / (b - a), (far - a) / (b - a)))
        enter, leave = max(enter, first), min(leave, second)
    return enter < leave


def is_blocked(terrain: Terrain, start: Vector3, end: Vector3) -> bool:
    """Whether ground or a building lies on the straight line between two points."""
    if any(_crosses(building, start, end) for building in terrain.buildings):
        return True
    if not terrain.hills:
        return False
    n = max(3, math.ceil(math.dist(start, end) / _STEP_M) + 1)
    x, y, z = np.linspace(start, end, n)[1:-1].T
    return bool(np.any(z < ground_height(terrain, x, y)))
