"""Random traffic for training and testing classifiers.

Drones and birds draw their paths, heights and starting places from the same families,
so none of those gives the answer away by construction. What remains is what the SRS
says differs: speed, size and moving parts. Speeds and sizes overlap on purpose.
"""

import math
from enum import StrEnum

import numpy as np

from cuas.contracts import Vector3
from cuas.rng import stream
from cuas.scenario import BirdStyle, Flock, Platform, Scenario, Target
from cuas.terrain import Terrain

LEG_S = 1.5  # time between waypoints
REACH_M = (300.0, 3500.0)  # where objects start, from the site centre

SPEED = {
    Platform.MULTIROTOR: (4.0, 20.0),
    Platform.FPV: (15.0, 40.0),
    Platform.FIXED_WING: (15.0, 30.0),
    Platform.BIRD: (5.0, 20.0),
    Platform.AIRCRAFT: (40.0, 70.0),
}
RCS_M2 = {  # spread evenly on a logarithmic scale
    Platform.MULTIROTOR: (0.008, 0.025),
    Platform.FPV: (0.004, 0.012),
    Platform.FIXED_WING: (0.008, 0.06),
    Platform.BIRD: (0.001, 0.03),
    Platform.AIRCRAFT: (1.0, 10.0),
}
DRONES = (Platform.MULTIROTOR, Platform.MULTIROTOR, Platform.FPV, Platform.FIXED_WING)


class Path(StrEnum):
    STRAIGHT = "straight"
    WEAVE = "weave"
    CIRCLE = "circle"
    WANDER = "wander"


def _waypoints(
    path: Path,
    speed: float,
    height: tuple[float, float],
    duration_s: float,
    rng: np.random.Generator,
) -> tuple[Vector3, ...]:
    distance = REACH_M[0] + (REACH_M[1] - REACH_M[0]) * math.sqrt(rng.random())
    bearing, heading = rng.uniform(0, 2 * math.pi, 2).tolist()
    x, y = distance * math.sin(bearing), distance * math.cos(bearing)
    z, floor, ceiling = float(rng.uniform(*height)), height[0] / 2, height[1] * 1.2
    if path is not Path.CIRCLE and rng.random() < 0.5:  # half of the rest head for the site
        heading = bearing + math.pi + float(rng.normal(0, 0.3))
    radius = float(rng.uniform(50, 400))
    swing, period = float(rng.uniform(0.2, 0.8)), float(rng.uniform(8, 30))
    side = float(rng.choice([-1.0, 1.0]))
    climb = 0.0
    points = [(x, y, z)]
    for i in range(math.ceil(duration_s / LEG_S) + 1):
        match path:
            case Path.STRAIGHT:
                direction = heading
            case Path.WEAVE:
                direction = heading + swing * math.sin(2 * math.pi * i * LEG_S / period)
            case Path.CIRCLE:
                heading += side * speed * LEG_S / radius
                direction = heading
            case Path.WANDER:
                heading += float(rng.normal(0, 0.35))
                direction = heading
        climb = 0.8 * climb + float(rng.normal(0, 0.3))
        x += speed * LEG_S * math.sin(direction)
        y += speed * LEG_S * math.cos(direction)
        z = min(max(z + climb * LEG_S, floor), ceiling)
        points.append((x, y, z))
    return tuple(points)


def _target(name: str, platform: Platform, duration_s: float, rng: np.random.Generator) -> Target:
    speed = float(rng.uniform(*SPEED[platform]))
    paths = [Path.STRAIGHT] if platform is Platform.AIRCRAFT else list(Path)
    path = paths[int(rng.integers(len(paths)))]
    height = (150.0, 450.0) if platform is Platform.AIRCRAFT else (30.0, 250.0)
    points = _waypoints(path, speed, height, duration_s, rng)
    if platform is Platform.MULTIROTOR and rng.random() < 0.3:  # stops part-way and hovers
        points = points[: max(2, int(len(points) * rng.uniform(0.3, 0.8)))]
    low, high = np.log(RCS_M2[platform])
    return Target(
        id=name,
        platform=platform,
        speed_mps=speed,
        waypoints=points,
        rcs_m2=math.exp(rng.uniform(low, high)),
        emitting=platform not in (Platform.BIRD, Platform.AIRCRAFT) and bool(rng.random() < 0.5),
    )


def random_traffic(site: Scenario, seed: int, duration_s: float = 60.0) -> Scenario:
    """Three drones, four lone birds, two small flocks and an aircraft, on open ground."""
    rng = stream(seed, "population")
    platforms = [DRONES[int(rng.integers(len(DRONES)))] for _ in range(3)]
    platforms += [Platform.BIRD] * 4 + [Platform.AIRCRAFT]
    targets = [
        _target(f"object-{i}", platform, duration_s, rng) for i, platform in enumerate(platforms)
    ]
    flocks = []
    for i, style in enumerate((BirdStyle.FLAPPING, BirdStyle.SOARING)):
        bearing, distance = rng.uniform(0, 2 * math.pi), rng.uniform(*REACH_M)
        flocks.append(
            Flock(
                id=f"flock-{i}",
                count=int(rng.integers(2, 5)),
                style=style,
                centre=(
                    float(distance * math.sin(bearing)),
                    float(distance * math.cos(bearing)),
                    float(rng.uniform(90, 250)),
                ),
                radius_m=float(rng.uniform(50, 500)),
                speed_mps=float(rng.uniform(6, 16)),
                spread_m=40.0,
            )
        )
    return site.model_copy(
        update={
            "name": "random-traffic",
            "description": "Random mix of drones, birds and aircraft",
            "seed": seed,
            "duration_s": duration_s,
            "targets": tuple(targets),
            "flocks": tuple(flocks),
            "terrain": Terrain(),
        }
    )
