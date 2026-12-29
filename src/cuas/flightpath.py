"""Turns a drone's waypoints and manoeuvre into the path it really flies (SRS-SCN-03).

The path is a list of points close enough together to look smooth, flown at constant
speed. Everything about it follows from the scenario, with nothing random.
"""

import math
from itertools import pairwise
from typing import Annotated, Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field

from cuas.contracts import Vector3
from cuas.geometry import Array
from cuas.terrain import Terrain, ground_height

Positive = Annotated[float, Field(gt=0)]
MAX_ACCELERATION = 15.0  # m/s^2, assumed for all drones
STEP_M = 5.0
LOOK_AHEAD_M = 60.0  # how early a terrain follower starts to climb


class _Manoeuvre(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)


class Loiter(_Manoeuvre):
    """Circle over the last waypoint."""

    kind: Literal["loiter"]
    radius_m: Positive
    turns: Annotated[float, Field(gt=0, le=1000)] = 3.0


class Weave(_Manoeuvre):
    """Swing from side to side of the route, to be harder to follow."""

    kind: Literal["evasive"]
    swing_m: Positive  # to either side
    period_s: Positive


class FollowTerrain(_Manoeuvre):
    """Stay just above the ground and buildings. The waypoints' heights are not used."""

    kind: Literal["terrain_following"]
    clearance_m: Positive


Manoeuvre = Annotated[Loiter | Weave | FollowTerrain, Field(discriminator="kind")]


def _along(waypoints: tuple[Vector3, ...], step: float) -> tuple[Array, Array, Array]:
    """Evenly spaced points, the distance to each, and the horizontal sideways direction."""
    points, distances, sideways = [], [], []
    travelled = 0.0
    for start, end in pairwise(waypoints):
        a, b = np.array(start), np.array(end)
        length = math.dist(start, end)
        flat = math.hypot(b[0] - a[0], b[1] - a[1])
        side = np.array([b[1] - a[1], a[0] - b[0], 0.0]) / flat if flat > 0 else np.zeros(3)
        for share in np.linspace(0, 1, max(2, math.ceil(length / step) + 1)):
            points.append(a + share * (b - a))
            distances.append(travelled + share * length)
            sideways.append(side)
        travelled += length
    return np.array(points), np.array(distances), np.array(sideways)


def _loiter(waypoints: tuple[Vector3, ...], how: Loiter, speed: float) -> Array:
    if speed**2 / how.radius_m > MAX_ACCELERATION:
        raise ValueError(f"cannot circle at {speed:g} m/s within {how.radius_m:g} m")
    centre = np.array(waypoints[-1])
    before = np.array(waypoints[-2]) if len(waypoints) > 1 else centre - np.array([0.0, 1.0, 0.0])
    first = math.atan2(before[0] - centre[0], before[1] - centre[1])
    count = math.ceil(how.turns * 2 * math.pi * how.radius_m / STEP_M)
    angles = first + np.linspace(0, how.turns * 2 * math.pi, count + 1)
    offsets = np.column_stack([np.sin(angles), np.cos(angles), np.zeros(len(angles))])
    circle = centre + how.radius_m * offsets
    return np.vstack([np.array(waypoints[:-1]).reshape(-1, 3), circle])


def _weave(waypoints: tuple[Vector3, ...], how: Weave, speed: float) -> Array:
    # A whole number of half swings per leg, so that every waypoint is still passed.
    parts = []
    for leg in pairwise(waypoints):
        points, distance, sideways = _along(leg, STEP_M)
        halves = max(1, round(2 * distance[-1] / (speed * how.period_s)))
        rate = math.pi * halves / distance[-1]  # radians per metre along the leg
        if how.swing_m * (rate * speed) ** 2 > MAX_ACCELERATION:
            raise ValueError(f"swinging {how.swing_m:g} m so quickly is beyond any drone here")
        swing = how.swing_m * np.sin(rate * distance)
        parts.append(points + swing[:, None] * sideways)
    return np.vstack(parts)


def _follow(waypoints: tuple[Vector3, ...], how: FollowTerrain, terrain: Terrain) -> Array:
    points, _, _ = _along(waypoints, STEP_M)
    height = ground_height(terrain, points[:, 0], points[:, 1])
    for building in terrain.buildings:
        above = np.all(
            np.abs(points[:, :2] - building.centre) <= np.array(building.size) / 2 + STEP_M, axis=1
        )
        height = np.where(above, np.maximum(height, building.height_m), height)
    # Climb early, then smooth. An average over the same width cannot dip below the ground.
    reach = round(LOOK_AHEAD_M / STEP_M)
    padded = np.pad(height, 2 * reach, mode="edge")
    windows = np.lib.stride_tricks.sliding_window_view(padded, 2 * reach + 1)
    highest = windows.max(axis=1)
    smooth = np.convolve(highest, np.ones(2 * reach + 1) / (2 * reach + 1), mode="valid")
    points[:, 2] = smooth + how.clearance_m
    return points


def flown_path(
    waypoints: tuple[Vector3, ...], manoeuvre: Manoeuvre | None, speed: float, terrain: Terrain
) -> tuple[Vector3, ...]:
    """Raises ValueError if a drone could not fly this."""
    if manoeuvre is None:
        return waypoints
    if speed <= 0:
        raise ValueError("a manoeuvre needs some speed")
    if isinstance(manoeuvre, Loiter):
        path = _loiter(waypoints, manoeuvre, speed)
    elif len(waypoints) < 2:
        raise ValueError("this manoeuvre needs at least two waypoints")
    elif isinstance(manoeuvre, Weave):
        path = _weave(waypoints, manoeuvre, speed)
    else:
        path = _follow(waypoints, manoeuvre, terrain)
    found: list[Vector3] = []
    for x, y, z in path.tolist():
        if not found or math.dist(found[-1], (x, y, z)) > 1e-6:
            found.append((x, y, z))
    return tuple(found)
