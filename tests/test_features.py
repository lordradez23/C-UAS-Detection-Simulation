import math

import numpy as np
import pytest

from cuas.contracts import ObjectClass, Signature, Track, TrackStatus
from cuas.detect.features import (
    MOTION_FEATURES,
    SIGNATURE_FEATURES,
    motion_features,
    signature_features,
)
from cuas.geometry import Array
from cuas.scenario import Platform, Radar
from cuas.sim.shapes import random_shape
from cuas.sim.signal import signature_power, synthesise

RADAR = Radar()
DRONE, BIRD, UNKNOWN = ObjectClass.DRONE, ObjectClass.BIRD, ObjectClass.UNKNOWN
VELOCITY = np.linspace(-78, 80, 128)


def track(time: float, state: tuple[float, ...], track_id: int = 1) -> Track:
    x, y, z, vx, vy, vz = state
    return Track(
        track_id=track_id,
        time=time,
        status=TrackStatus.CONFIRMED,
        state=(x, y, z, vx, vy, vz),
        covariance=tuple(tuple(row) for row in np.eye(6).tolist()),
        class_probabilities={c: float(c is UNKNOWN) for c in ObjectClass},
        sensor_ids=("radar-1",),
    )


def named(features: Array, names: tuple[str, ...]) -> dict[str, float]:
    assert len(features) == len(names)
    return dict(zip(names, features.tolist(), strict=True))


def dwell(platform: Platform, seed: int, distance: float = 400.0) -> Signature:
    rng = np.random.default_rng(seed)
    iq = synthesise(
        RADAR,
        platform,
        0.01,
        np.array([0.0, distance, 60]),
        np.array([4.0, -12.0, 0]),
        RADAR.track_dwell_s,
        rng,
        shape=random_shape(platform, rng),
    )
    velocity, power = signature_power(RADAR, iq, -12.0)
    return Signature("radar-1", 1, 0.0, 0.1, velocity, power)


@pytest.mark.req("SRS-CLS-03")
def test_motion_features_describe_straight_and_circling_flight() -> None:
    straight = [track(t, (0, 1000 - 20 * t, 100, 0, -20, 0)) for t in range(11)]
    found = named(motion_features(straight), MOTION_FEATURES)
    assert found["mean_speed"] == found["lowest_speed"] == 20
    assert found["straightness"] == pytest.approx(1)
    assert found["turn_rate"] == 0

    w = 0.2
    circling = [
        track(
            t,
            (
                50 * math.sin(w * t),
                50 * math.cos(w * t),
                100,
                10 * math.cos(w * t),
                -10 * math.sin(w * t),
                0,
            ),
        )
        for t in range(11)
    ]
    found = named(motion_features(circling), MOTION_FEATURES)
    assert found["turn_rate"] == pytest.approx(w)
    assert found["turn_steadiness"] == pytest.approx(1)
    assert found["straightness"] == pytest.approx(2 * math.sin(1) / 2, abs=0.01)
    assert np.isfinite(motion_features(straight[:1])).all()


def test_position_on_the_map_is_not_used() -> None:
    """Otherwise a classifier could learn where the test traffic was placed."""
    here = [track(t, (0, 1000 - 20 * t, 100, 0, -20, 0)) for t in range(11)]
    there = [track(t, (2000, -500 - 20 * t, 250, 0, -20, 0)) for t in range(11)]
    assert motion_features(here) == pytest.approx(motion_features(there))


def test_signature_features_see_rotors_as_wide_and_regular() -> None:
    drone = dwell(Platform.MULTIROTOR, 1)
    bird = dwell(Platform.BIRD, 1)
    rotors = named(signature_features(drone.velocity, drone.power_db), SIGNATURE_FEATURES)
    wings = named(signature_features(bird.velocity, bird.power_db), SIGNATURE_FEATURES)
    assert rotors["excess_20_to_40"] > wings["excess_20_to_40"] + 1
    assert rotors["line_contrast"] > wings["line_contrast"]
