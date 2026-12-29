"""Zones and approved flights: shapes on the map with height limits.

Shared by the scenario files and the detection domain, which is told the site's zones
and its register of approved flights but never which drone holds an approval.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from itertools import pairwise
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from cuas.contracts import Vector3

Positive = Annotated[float, Field(gt=0)]
NonNegative = Annotated[float, Field(ge=0)]
Identifier = Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9_-]*$")]
Point = tuple[float, float]
DRIFT_MPS = 0.1  # closing in more slowly than this does not count as approaching


class _Config(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)


class Circle(_Config):
    shape: Literal["circle"]
    centre: Point = (0.0, 0.0)
    radius_m: Positive

    def offset(self, x: float, y: float) -> Point:
        """The shortest move that reaches the area; zero if already inside."""
        dx, dy = self.centre[0] - x, self.centre[1] - y
        distance = math.hypot(dx, dy)
        if distance <= self.radius_m:
            return (0.0, 0.0)
        share = 1 - self.radius_m / distance
        return (dx * share, dy * share)


class Polygon(_Config):
    shape: Literal["polygon"]
    vertices: Annotated[tuple[Point, ...], Field(min_length=3)]

    @property
    def edges(self) -> list[tuple[Point, Point]]:
        return list(pairwise((*self.vertices, self.vertices[0])))

    @model_validator(mode="after")
    def _check(self) -> Self:
        edges = self.edges
        if any(a == b for a, b in edges):
            raise ValueError("consecutive vertices must differ")
        for i, first in enumerate(edges):
            for second in edges[i + 2 : len(edges) - (i == 0)]:
                if _cross(*first, *second):
                    raise ValueError("edges must not cross")
        return self

    def offset(self, x: float, y: float) -> Point:
        """The shortest move that reaches the area; zero if already inside."""
        inside = False
        best = (math.inf, 0.0)
        for (ax, ay), (bx, by) in self.edges:
            if (ay > y) != (by > y) and x < ax + (y - ay) * (bx - ax) / (by - ay):
                inside = not inside
            ex, ey = bx - ax, by - ay
            along = ((x - ax) * ex + (y - ay) * ey) / (ex * ex + ey * ey)
            along = min(max(along, 0.0), 1.0)
            best = min(
                best, (ax + along * ex - x, ay + along * ey - y), key=lambda m: math.hypot(*m)
            )
        return (0.0, 0.0) if inside else best


def _side(a: Point, b: Point, p: Point) -> float:
    return (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])


def _cross(a: Point, b: Point, c: Point, d: Point) -> bool:
    return (
        _side(a, b, c) * _side(a, b, d) <= 0
        and _side(c, d, a) * _side(c, d, b) <= 0
        and (_side(a, b, c) != 0 or _side(a, b, d) != 0)
    )


class Volume(_Config):
    area: Annotated[Circle | Polygon, Field(discriminator="shape")]
    floor_m: NonNegative = 0.0
    ceiling_m: Positive = 500.0

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.ceiling_m <= self.floor_m:
            raise ValueError("ceiling_m must be above floor_m")
        return self

    def contains(self, position: Vector3) -> bool:
        x, y, z = position
        return self.floor_m <= z <= self.ceiling_m and self.area.offset(x, y) == (0.0, 0.0)


class ZoneKind(StrEnum):
    """Most severe first."""

    CRITICAL = "critical"
    WARNING = "warning"
    SURVEILLANCE = "surveillance"


SEVERITY = {kind: rank for rank, kind in enumerate(ZoneKind)}


class Zone(Volume):
    id: Identifier
    kind: ZoneKind


class ApprovedFlight(Volume):
    """Permission for one identity to fly in one volume for a time."""

    id: Annotated[str, Field(min_length=1, max_length=40)]
    start_s: NonNegative = 0.0
    end_s: Positive | None = None  # until the end if omitted

    @model_validator(mode="after")
    def _check_times(self) -> Self:
        if self.end_s is not None and self.end_s <= self.start_s:
            raise ValueError("end_s must be after start_s")
        return self

    def active(self, time: float) -> bool:
        return self.start_s <= time and (self.end_s is None or time < self.end_s)

    def covers(self, position: Vector3, time: float) -> bool:
        return self.active(time) and self.contains(position)


def zone_at(zones: Sequence[Zone], position: Vector3) -> Zone | None:
    """The most severe zone holding a position."""
    inside = [zone for zone in zones if zone.contains(position)]
    return min(inside, key=lambda z: SEVERITY[z.kind], default=None)


@dataclass(frozen=True)
class Approach:
    """Horizontal movement relative to the nearest edge of the area being protected."""

    distance_m: float  # 0 inside
    closing_mps: float  # negative when moving away; 0 inside

    @property
    def time_s(self) -> float | None:
        """Time to reach the edge at the present closing speed. None if not approaching."""
        if self.distance_m == 0:
            return 0.0
        return self.distance_m / self.closing_mps if self.closing_mps > DRIFT_MPS else None


def approach(zones: Sequence[Zone], state: Sequence[float]) -> Approach:
    """Movement towards the nearest zone of the most severe kind the site has."""
    worst = min(SEVERITY[zone.kind] for zone in zones)
    x, y, _, vx, vy, _ = state
    dx, dy = min(
        (zone.area.offset(x, y) for zone in zones if SEVERITY[zone.kind] == worst),
        key=lambda move: math.hypot(*move),
    )
    distance = math.hypot(dx, dy)
    closing = (dx * vx + dy * vy) / distance if distance > 0 else 0.0
    return Approach(distance, closing)
