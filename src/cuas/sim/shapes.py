"""Moving parts of each kind of object, which give it its micro-Doppler signature.

All values are assumptions about generic objects. No two objects are alike: each gets
its own shape, so that a classifier cannot succeed by memorising five examples.
"""

import math
from dataclasses import dataclass

import numpy as np

from cuas.scenario import Platform


@dataclass(frozen=True)
class Rotor:
    count: int
    blades: int
    radius_m: float
    speed_hz: float
    blade_rcs_m2: float  # of one blade seen exactly broadside
    faces_forward: bool = False  # propeller, rather than lifting rotor


@dataclass(frozen=True)
class Wings:
    span_m: float  # one wing
    beat_hz: float
    amplitude_rad: float
    wing_rcs_m2: float


Shape = Rotor | Wings

# Typical examples.
SHAPES: dict[Platform, Shape] = {
    Platform.MULTIROTOR: Rotor(4, 2, 0.12, 95.0, 1.5e-3),
    Platform.FPV: Rotor(4, 3, 0.064, 350.0, 5e-4),
    Platform.FIXED_WING: Rotor(1, 2, 0.13, 120.0, 2e-3, faces_forward=True),
    Platform.BIRD: Wings(0.35, 6.0, math.radians(40), 1.5e-3),
    Platform.AIRCRAFT: Rotor(1, 2, 0.95, 40.0, 0.3, faces_forward=True),
}


def random_shape(platform: Platform, rng: np.random.Generator, *, flapping: bool = True) -> Shape:
    """A plausible individual. Rotor speed follows from size, as tip speeds vary less."""

    def between(low: float, high: float) -> float:
        return float(rng.uniform(low, high))

    def spread(low: float, high: float) -> float:
        """Evenly spread on a logarithmic scale."""
        return math.exp(between(math.log(low), math.log(high)))

    def rotor(
        counts: list[int],
        blades: list[int],
        radius: tuple[float, float],
        tip_speed: tuple[float, float],
        rcs: tuple[float, float],
        *,
        forward: bool,
    ) -> Rotor:
        size = between(*radius)
        return Rotor(
            count=int(rng.choice(counts)),
            blades=int(rng.choice(blades)),
            radius_m=size,
            speed_hz=between(*tip_speed) / (2 * math.pi * size),
            blade_rcs_m2=spread(*rcs),
            faces_forward=forward,
        )

    match platform:
        case Platform.MULTIROTOR:
            return rotor(
                [4, 4, 4, 6, 8], [2, 2, 3], (0.07, 0.19), (45, 85), (4e-4, 4e-3), forward=False
            )
        case Platform.FPV:
            return rotor([4], [2, 3, 3], (0.05, 0.08), (90, 160), (2e-4, 1e-3), forward=False)
        case Platform.FIXED_WING:
            return rotor([1, 1, 2], [2, 2, 3], (0.10, 0.20), (70, 130), (5e-4, 4e-3), forward=True)
        case Platform.AIRCRAFT:
            return rotor([1, 1, 2], [2, 3], (0.8, 1.1), (180, 280), (0.1, 1.0), forward=True)
        case Platform.BIRD:
            span = spread(0.15, 0.6)
            return Wings(
                span_m=span,
                beat_hz=6 * (0.35 / span) ** 0.8 * between(0.8, 1.25),  # small birds beat faster
                amplitude_rad=math.radians(between(25, 50)) if flapping else 0.0,
                wing_rcs_m2=spread(5e-4, 4e-3),
            )
