"""Which plot belongs to which track, when several could.

Input is a matrix of likelihood ratios, one row per track and one column per plot:
how much better "this track caused this plot" explains the data than "the track was
missed and the plot was false". Each track causes at most one plot and each plot has
at most one cause.
"""

import numpy as np
from scipy.optimize import linear_sum_assignment

from cuas.geometry import Array


def joint_probabilities(ratios: Array, tolerance: float = 1e-6, limit: int = 200) -> Array:
    """JPDA: the probability of each pairing, allowing for all the others.

    Exact JPDA sums over every possible set of pairings, which grows explosively in a
    flock. This uses belief propagation instead (Williams and Lau, IEEE Transactions on
    Aerospace and Electronic Systems, 2014): tracks and plots exchange messages about
    how contested each pairing is until they agree. It is exact when no plots are
    contested in a loop and close otherwise.
    """
    if ratios.size == 0:
        return np.zeros_like(ratios)
    free = np.ones_like(ratios)  # belief that a plot is not claimed by another track
    for _ in range(limit):
        weighted = ratios * free
        claim = ratios / (1 + weighted.sum(axis=1, keepdims=True) - weighted)
        updated = 1 / (1 + claim.sum(axis=0, keepdims=True) - claim)
        change = np.max(np.abs(updated - free))
        free = updated
        if change < tolerance:
            break
    weighted = ratios * free
    return np.asarray(weighted / (1 + weighted.sum(axis=1, keepdims=True)), dtype=np.float64)


def nearest_probabilities(ratios: Array) -> Array:
    """The baseline: commit fully to the single best set of pairings."""
    chosen = np.zeros_like(ratios)
    if ratios.size == 0:
        return chosen
    gain = np.log(np.maximum(ratios, 1e-300))
    # A pairing with a ratio below 1 is worse than no pairing.
    rows, columns = linear_sum_assignment(np.maximum(gain, 0), maximize=True)
    keep = gain[rows, columns] > 0
    chosen[rows[keep], columns[keep]] = 1.0
    return chosen
