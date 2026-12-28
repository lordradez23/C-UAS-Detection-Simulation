"""Extended Kalman filter for a target moving at nearly constant velocity.

State is position and velocity in site coordinates. The motion model is linear;
the radar measurement is not, so each update linearises it about the prediction.
"""

import math
from dataclasses import dataclass

import numpy as np

from cuas.geometry import Array, direction, observe, wrap_angle


@dataclass(frozen=True)
class Estimate:
    mean: Array
    covariance: Array


def transition(dt: float, acceleration_density: float) -> tuple[Array, Array]:
    """Constant-velocity transition and its process noise (white-noise acceleration)."""
    eye = np.eye(3)
    f = np.block([[eye, dt * eye], [np.zeros((3, 3)), eye]])
    q = acceleration_density * np.block(
        [[dt**3 / 3 * eye, dt**2 / 2 * eye], [dt**2 / 2 * eye, dt * eye]]
    )
    return f, q


def predict(estimate: Estimate, dt: float, acceleration_density: float) -> Estimate:
    f, q = transition(dt, acceleration_density)
    return Estimate(f @ estimate.mean, f @ estimate.covariance @ f.T + q)


def radar_jacobian(position: Array, velocity: Array) -> Array:
    """Derivative of ``observe`` with respect to position and velocity."""
    x, y, z = position
    r = float(np.linalg.norm(position))
    ground = max(math.hypot(x, y), 1.0)  # azimuth is undefined directly overhead
    unit = position / r
    radial_velocity = float(unit @ velocity)
    jacobian = np.zeros((4, 6))
    jacobian[0, :3] = unit
    jacobian[1, :3] = [y / ground**2, -x / ground**2, 0.0]
    jacobian[2, :3] = [-x * z / (r**2 * ground), -y * z / (r**2 * ground), ground / r**2]
    jacobian[3, :3] = (velocity - radial_velocity * unit) / r
    jacobian[3, 3:] = unit
    return jacobian


@dataclass(frozen=True)
class Innovation:
    """Difference between a measurement and its prediction."""

    residual: Array
    covariance: Array
    jacobian: Array

    @property
    def distance_squared(self) -> float:
        """Squared Mahalanobis distance: how surprising the measurement is."""
        return float(self.residual @ np.linalg.solve(self.covariance, self.residual))


def innovate(estimate: Estimate, measurement: Array, noise: Array, sensor: Array) -> Innovation:
    position, velocity = estimate.mean[:3] - sensor, estimate.mean[3:]
    residual = measurement - observe(position, velocity)
    residual[1] = wrap_angle(residual[1])
    h = radar_jacobian(position, velocity)
    return Innovation(residual, h @ estimate.covariance @ h.T + noise, h)


def update(estimate: Estimate, innovation: Innovation, noise: Array) -> Estimate:
    h = innovation.jacobian
    gain = np.linalg.solve(innovation.covariance, h @ estimate.covariance).T
    keep = np.eye(6) - gain @ h
    # Joseph form: stays symmetric and positive definite despite rounding.
    covariance = keep @ estimate.covariance @ keep.T + gain @ noise @ gain.T
    return Estimate(estimate.mean + gain @ innovation.residual, (covariance + covariance.T) / 2)


def initiate(measurement: Array, noise: Array, sensor: Array, cross_speed_sigma: float) -> Estimate:
    """First estimate from one radar plot.

    Radar measures only the radial part of velocity. The part across the line of
    sight starts at zero with a deliberately wide uncertainty.
    """
    distance, azimuth, elevation, radial_velocity = measurement
    unit = direction(azimuth, elevation)
    position = distance * unit
    # Inverse of the position part of the measurement Jacobian.
    to_position = np.linalg.inv(radar_jacobian(position, np.zeros(3))[:3, :3])
    along = np.outer(unit, unit)
    covariance = np.zeros((6, 6))
    covariance[:3, :3] = to_position @ noise[:3, :3] @ to_position.T
    covariance[3:, 3:] = noise[3, 3] * along + cross_speed_sigma**2 * (np.eye(3) - along)
    return Estimate(np.concatenate([sensor + position, radial_velocity * unit]), covariance)
