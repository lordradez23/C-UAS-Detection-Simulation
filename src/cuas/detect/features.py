"""Numbers that describe how a track moves, and what a long radar dwell on it shows.

Left out on purpose: range, bearing, height and echo strength corrected for range. In a
simulation they mostly reveal how the test traffic was laid out, or repeat an assumed
radar cross-section.
"""

from collections.abc import Sequence

import numpy as np

from cuas.contracts import Track
from cuas.geometry import Array, wrap_angle

MOTION_FEATURES = (
    "mean_speed",
    "speed_spread",
    "lowest_speed",
    "highest_speed",
    "climb_spread",
    "turn_rate",
    "turn_steadiness",
    "straightness",
    "position_sigma",
    "samples",
)


def motion_features(history: Sequence[Track]) -> Array:
    """Describes samples of one track, oldest first, taken about a second apart."""
    states = np.array([t.state for t in history])
    speed = np.hypot(states[:, 3], states[:, 4])
    steps = np.diff(states[:, :2], axis=0)
    seconds = max(history[-1].time - history[0].time, 1e-3)
    if len(history) > 1:
        turns = wrap_angle(np.diff(np.arctan2(states[:, 3], states[:, 4])))
        # A slow target's heading is mostly noise.
        turns = turns * np.minimum(speed[1:] / 3.0, 1.0)
        length = float(np.sum(np.hypot(*steps.T)))
        straight = float(np.hypot(*(states[-1, :2] - states[0, :2]))) / max(length, 1.0)
        turning = float(np.sum(np.abs(turns)))
        steadiness = abs(float(np.sum(turns))) / max(turning, 1e-3)
    else:
        straight, turning, steadiness = 1.0, 0.0, 0.0
    sigma = np.sqrt(np.trace(np.array(history[-1].covariance)[:3, :3]))
    return np.array(
        [
            speed.mean(),
            speed.std(),
            speed.min(),
            speed.max(),
            states[:, 5].std(),
            turning / seconds,
            steadiness,
            straight,
            sigma,
            len(history),
        ]
    )


SIGNATURE_FEATURES = (
    "body_db",
    "body_width",
    "excess_3_to_10",
    "excess_10_to_20",
    "excess_20_to_40",
    "excess_above_40",
    "lopsidedness",
    "line_contrast",
    "line_spacing",
    "flashing",
    "loudest_far_db",
)


def signature_features(velocity: Array, power_db: Array) -> Array:
    """Describes one dwell. ``power_db`` is (velocity, time) relative to noise."""
    power = 10 ** (power_db / 10)
    mean = power.mean(axis=1)
    away = np.abs(velocity)
    body, far = away <= 6, away > 10

    def excess(low: float, high: float) -> float:
        """How far power in a band is above noise, compressed to a workable scale."""
        band = (away > low) & (away <= high)
        return float(np.log10(max(float(mean[band].mean()) - 1, 0.01)))

    centre = np.maximum(mean[body] - 1, 0)
    width = np.sqrt(np.sum(centre * velocity[body] ** 2) / max(float(centre.sum()), 1e-6))
    plus, minus = mean[far & (velocity > 0)].mean(), mean[far & (velocity < 0)].mean()

    # Rotors put power on evenly spaced lines, so the spectrum repeats itself.
    level = np.log(np.maximum(mean, 0.1))
    sides = [level[far & (velocity > 0)], level[far & (velocity < 0)]]
    repeats = []
    for side in sides:
        flat = side - side.mean()
        whole = max(float(flat @ flat), 1e-9)
        repeats.append([float(flat[lag:] @ flat[:-lag]) / whole for lag in range(2, 20)])
    over_time = power[far].mean(axis=0)
    return np.array(
        [
            10 * np.log10(max(float(mean[body].max()), 0.1)),
            width,
            excess(3, 10),
            excess(10, 20),
            excess(20, 40),
            excess(40, 1e3),
            abs(float(np.log(plus / minus))),
            float(np.std(mean[far]) / mean[far].mean()),
            float(np.mean(repeats, axis=0).max()),
            float(over_time.std() / over_time.mean()),
            10 * np.log10(float(mean[far].max())),
        ]
    )
