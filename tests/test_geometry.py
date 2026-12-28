import math

import numpy as np
import pytest
from hypothesis import assume, given
from hypothesis import strategies as st

from cuas.detect.ekf import radar_jacobian
from cuas.geometry import direction, observe, wrap_angle

coordinate = st.floats(-5000, 5000)
speed = st.floats(-40, 40)
points = st.tuples(coordinate, coordinate, st.floats(0, 500))
velocities = st.tuples(speed, speed, speed)


@pytest.mark.parametrize(
    ("position", "velocity", "expected"),
    [
        ((0, 1000, 0), (0, -20, 0), (1000, 0, 0, -20)),  # due north, approaching
        ((1000, 0, 0), (0, 20, 0), (1000, math.pi / 2, 0, 0)),  # due east, crossing
        ((0, -300, 400), (0, 0, 5), (500, math.pi, math.atan(4 / 3), 4)),  # south, climbing
        ((-100, 0, 100), (-10, 0, 0), (100 * 2**0.5, -math.pi / 2, math.pi / 4, 10 / 2**0.5)),
    ],
)
def test_observation_matches_hand_worked_cases(
    position: tuple[float, ...], velocity: tuple[float, ...], expected: tuple[float, ...]
) -> None:
    assert observe(np.array(position, float), np.array(velocity, float)) == pytest.approx(expected)


@given(points)
def test_direction_inverts_observation(point: tuple[float, float, float]) -> None:
    position = np.array(point)
    assume(np.linalg.norm(position) > 1)
    distance, azimuth, elevation, _ = observe(position, np.zeros(3))
    assert distance * direction(azimuth, elevation) == pytest.approx(position, abs=1e-6)


@given(points, velocities)
def test_jacobian_matches_numerical_derivative(
    point: tuple[float, float, float], velocity: tuple[float, float, float]
) -> None:
    assume(math.hypot(point[0], point[1]) > 50)
    state = np.array([*point, *velocity])
    numeric = np.zeros((4, 6))
    for i in range(6):
        step = np.zeros(6)
        step[i] = 1e-3
        ahead, behind = state + step, state - step
        difference = observe(ahead[:3], ahead[3:]) - observe(behind[:3], behind[3:])
        difference[1] = wrap_angle(difference[1])
        numeric[:, i] = difference / 2e-3
    assert np.allclose(radar_jacobian(state[:3], state[3:]), numeric, atol=1e-6)


@given(st.floats(-50, 50))
def test_wrapped_angle_is_equivalent_and_in_range(angle: float) -> None:
    wrapped = wrap_angle(angle)
    assert -math.pi <= wrapped <= math.pi
    assert math.cos(wrapped) == pytest.approx(math.cos(angle), abs=1e-9)
    assert math.sin(wrapped) == pytest.approx(math.sin(angle), abs=1e-9)


def test_sensor_position_has_no_direction() -> None:
    with pytest.raises(ValueError, match="no direction"):
        observe(np.zeros(3), np.zeros(3))
