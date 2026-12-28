"""Radar equation and detection theory (SRS appendix A.1)."""

import math

from cuas.scenario import Radar

BOLTZMANN = 1.380649e-23
REFERENCE_TEMPERATURE_K = 290.0


def from_db(decibels: float) -> float:
    return float(10 ** (decibels / 10))


def mean_snr(radar: Radar, distance_m: float, rcs_m2: float, integration_s: float) -> float:
    """Average signal-to-noise ratio after coherently integrating for ``integration_s``."""
    signal = (
        radar.average_power_w
        * integration_s
        * from_db(radar.antenna_gain_db) ** 2
        * radar.wavelength_m**2
        * rcs_m2
        / ((4 * math.pi) ** 3 * distance_m**4)
    )
    noise = BOLTZMANN * REFERENCE_TEMPERATURE_K * from_db(radar.noise_figure_db)
    return signal / (noise * from_db(radar.losses_db))


def detection_threshold(false_alarm_probability: float) -> float:
    """Threshold on received power, in units of mean noise power."""
    return -math.log(false_alarm_probability)


def swerling1_pd(snr: float, false_alarm_probability: float) -> float:
    """Detection probability for a target whose echo fades randomly from scan to scan."""
    return float(false_alarm_probability ** (1 / (1 + snr)))
