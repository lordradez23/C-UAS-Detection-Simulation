"""Interacting multiple models (IMM): three guesses at how a target is moving.

Every track is followed by all three at once, each weighted by how well it has been
predicting. All use the same six numbers: position and velocity.
"""

from enum import IntEnum
from functools import lru_cache

import numpy as np
from scipy.linalg import expm

from cuas.detect.ekf import transition
from cuas.geometry import Array


class Motion(IntEnum):
    STEADY = 0  # nearly constant velocity
    MANOEUVRE = 1  # the same, with room for hard turns
    HOVER = 2  # velocity dies away within about a second


STEADY_DENSITY = 0.3  # acceleration noise, m^2/s^3
MANOEUVRE_DENSITY = 40.0
CLIMB_SHARE = 0.1  # hard turns are mostly horizontal
HOVER_DENSITY = 0.5
HOVER_TIME_S = 1.0  # time constant with which a stopping target loses speed

# Rates per second of changing from one kind of motion (row) to another (column). Assumed.
_RATES = np.array(
    [
        [0.0, 1 / 20, 1 / 60],
        [1 / 4, 0.0, 1 / 10],
        [1 / 30, 1 / 20, 0.0],
    ]
)
INITIAL_WEIGHTS = np.array([0.75, 0.2, 0.05])


def _hover(dt: float) -> tuple[Array, Array]:
    """Transition and noise of a velocity that decays (Ornstein-Uhlenbeck process)."""
    eye, tau, q = np.eye(3), HOVER_TIME_S, HOVER_DENSITY
    keep = np.exp(-dt / tau)
    f = np.block([[eye, tau * (1 - keep) * eye], [np.zeros((3, 3)), keep * eye]])
    position = q * tau**2 * (dt - 2 * tau * (1 - keep) + tau / 2 * (1 - keep**2))
    cross = q * tau**2 / 2 * (1 - keep) ** 2
    speed = q * tau / 2 * (1 - keep**2)
    return f, np.block([[position * eye, cross * eye], [cross * eye, speed * eye]])


@lru_cache(maxsize=256)
def _models(dt: float) -> tuple[Array, Array, Array]:
    """Transitions (3, 6, 6), noises (3, 6, 6) and switching probabilities (3, 3)."""
    steady, steady_noise = transition(dt, STEADY_DENSITY)
    hard, hard_noise = transition(dt, MANOEUVRE_DENSITY)
    vertical = np.array([1, 1, CLIMB_SHARE, 1, 1, CLIMB_SHARE])
    hard_noise = hard_noise * np.sqrt(np.outer(vertical, vertical))
    pairs = ((steady, steady_noise), (hard, hard_noise), _hover(dt))
    switching = expm((_RATES - np.diag(_RATES.sum(axis=1))) * dt)
    return np.array([f for f, _ in pairs]), np.array([q for _, q in pairs]), switching


def predict(mean: Array, covariance: Array, weights: Array, dt: float) -> tuple[Array, ...]:
    """Move tracks forward. Shapes: (n, 3, 6), (n, 3, 6, 6) and (n, 3).

    Each model starts from a blend of all three, weighted by the chance that the target
    has just changed from that kind of motion to this one.
    """
    if dt == 0 or len(mean) == 0:
        return mean, covariance, weights
    f, q, switching = _models(round(dt, 9))
    joint = weights[:, :, None] * switching  # (n, from, to)
    after = joint.sum(axis=1)
    share = joint / after[:, None, :]
    blended = np.einsum("nft,nfi->nti", share, mean)
    offset = mean[:, :, None, :] - blended[:, None, :, :]  # (n, from, to, 6)
    spread = np.einsum("nft,nfij->ntij", share, covariance) + np.einsum(
        "nft,nfti,nftj->ntij", share, offset, offset
    )
    moved = np.einsum("tij,ntj->nti", f, blended)
    return moved, f @ spread @ np.swapaxes(f, -1, -2) + q, after


def combine(mean: Array, covariance: Array, weights: Array) -> tuple[Array, Array]:
    """One estimate per track: the weighted mean, and a covariance that includes disagreement."""
    centre = np.einsum("nm,nmi->ni", weights, mean)
    offset = mean - centre[:, None]
    total = np.einsum("nm,nmij->nij", weights, covariance) + np.einsum(
        "nm,nmi,nmj->nij", weights, offset, offset
    )
    return centre, (total + np.swapaxes(total, -1, -2)) / 2
