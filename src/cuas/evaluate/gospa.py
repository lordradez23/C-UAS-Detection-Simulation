"""GOSPA: one error combining accuracy, missed targets and false tracks.

Rahmathullah, Garcia-Fernandez and Svensson, FUSION 2017, with alpha = 2.
"""

from dataclasses import dataclass

import numpy as np
from scipy.optimize import linear_sum_assignment

from cuas.geometry import Array


@dataclass(frozen=True)
class Gospa:
    distance: float
    localisation: float  # sum of (error ** order) over matched pairs
    missed: int
    false: int


def gospa(truths: Array, tracks: Array, cutoff: float, order: float = 2.0) -> Gospa:
    """Compare true and estimated positions, each an array of shape (n, 3).

    An estimate further than ``cutoff`` from every target counts as one false
    track plus one missed target. Each of those costs ``cutoff ** order / 2``.
    """
    if cutoff <= 0 or order < 1:
        raise ValueError("cutoff must be positive and order at least 1")
    truths, tracks = truths.reshape(-1, 3), tracks.reshape(-1, 3)
    errors = np.linalg.norm(truths[:, None, :] - tracks[None, :, :], axis=2)
    rows, columns = linear_sum_assignment(np.minimum(errors, cutoff) ** order)
    paired = errors[rows, columns]
    paired = paired[paired < cutoff]

    localisation = float(np.sum(paired**order))
    missed, false = len(truths) - len(paired), len(tracks) - len(paired)
    total = localisation + cutoff**order / 2 * (missed + false)
    return Gospa(float(total ** (1 / order)), localisation, missed, false)
