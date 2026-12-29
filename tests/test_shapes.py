import math

import numpy as np
import pytest

from cuas.scenario import Platform, Radar
from cuas.sim.shapes import Rotor, Wings, random_shape

RADAR = Radar()


@pytest.mark.parametrize("platform", list(Platform))
def test_no_two_objects_are_alike(platform: Platform) -> None:
    rng = np.random.default_rng(3)
    shapes = [random_shape(platform, rng) for _ in range(50)]
    assert len(set(shapes)) == 50
    for shape in shapes:
        if isinstance(shape, Rotor):
            tip = 2 * math.pi * shape.radius_m * shape.speed_hz
            assert 45 <= tip <= 280
        else:
            assert isinstance(shape, Wings)
            assert 2 < shape.beat_hz < 16


def test_soaring_birds_hold_their_wings_still() -> None:
    shape = random_shape(Platform.BIRD, np.random.default_rng(1), flapping=False)
    assert isinstance(shape, Wings)
    assert shape.amplitude_rad == 0
