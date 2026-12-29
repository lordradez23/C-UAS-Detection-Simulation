"""Single radar dwells on objects used only once, for training and testing classifiers."""

import math

import numpy as np
from common import ROOT

from cuas.detect.models import CLASSES
from cuas.geometry import Array
from cuas.population import DRONES, RCS_M2, SPEED
from cuas.rng import stream
from cuas.scenario import Platform, Radar, load_scenario
from cuas.sim.shapes import random_shape
from cuas.sim.signal import signature_power, synthesise

SITE = load_scenario(ROOT / "scenarios/s1-single-inbound.yaml")
RADAR = Radar()
RANGE_M = (150.0, 4000.0)


def example_dwell(seed: int, *, moving_parts: bool = True) -> tuple[Array, Array, int, float]:
    """One dwell on an object used only once: velocities, power, class index and range."""
    rng = stream(seed, "example dwell")
    kind = seed % len(CLASSES)
    platform = (DRONES[int(rng.integers(len(DRONES)))], Platform.BIRD, Platform.AIRCRAFT)[kind]
    distance = math.exp(rng.uniform(*np.log(RANGE_M)))
    bearing, heading = rng.uniform(0, 2 * math.pi, 2)
    elevation = rng.uniform(0.01, 0.4)
    flat = distance * math.cos(elevation)
    position = np.array(
        [flat * math.sin(bearing), flat * math.cos(bearing), distance * math.sin(elevation)]
    )
    speed = rng.uniform(*SPEED[platform])
    if platform is Platform.MULTIROTOR and rng.random() < 0.15:
        speed = 0.0
    velocity = np.array(
        [speed * math.sin(heading), speed * math.cos(heading), rng.normal(0, 1) if speed else 0]
    )
    low, high = np.log(RCS_M2[platform])
    iq = synthesise(
        RADAR,
        platform,
        math.exp(rng.uniform(low, high)),
        position,
        velocity,
        RADAR.track_dwell_s,
        rng,
        shape=random_shape(platform, rng, flapping=bool(rng.random() < 0.7)),
        moving_parts=moving_parts,
    )
    radial = float(position @ velocity) / distance
    # The tracker knows the velocity only roughly.
    axis, power = signature_power(RADAR, iq, radial + float(rng.normal(0, 0.6)))
    return axis, power.astype(np.float32), kind, distance
