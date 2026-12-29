import numpy as np
import pytest

from cuas.scenario import Platform, Radar
from cuas.sim.signal import signature_power, synthesise

RADAR = Radar()


def test_velocity_is_counted_from_the_body() -> None:
    iq = synthesise(
        RADAR,
        Platform.MULTIROTOR,
        1.0,
        np.array([0.0, 500, 0]),
        np.array([0.0, -20, 0]),
        0.1,
        np.random.default_rng(1),
        moving_parts=False,
    )
    velocity, power = signature_power(RADAR, iq, -17.0)
    assert velocity[power.mean(axis=1).argmax()] == pytest.approx(-3.0, abs=0.7)
