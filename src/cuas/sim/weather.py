"""How weather affects each sensor. Rain on a 2.4 GHz link is negligible and ignored."""

import math

from cuas.scenario import Weather

# ITU-R P.838-3, horizontal polarisation: log10(k) and alpha as sums of bell curves
# in log10(frequency in GHz). Each row is (height, centre, width).
_K_TERMS = (
    (-5.33980, -0.10008, 1.13098),
    (-0.35351, 1.26970, 0.45400),
    (-0.23789, 0.86036, 0.15354),
    (-0.94158, 0.64552, 0.16817),
)
_ALPHA_TERMS = (
    (-0.14318, 1.82442, -0.55187),
    (0.29591, 0.77564, 0.19822),
    (0.32177, 0.63773, 0.13164),
    (-5.37610, -0.96230, 1.47828),
    (16.1721, -3.29980, 3.43990),
)


def radar_rain_loss_db_per_km(frequency_hz: float, rain_mm_h: float) -> float:
    """One-way loss in rain (ITU-R P.838-3)."""
    if rain_mm_h == 0:
        return 0.0
    f = math.log10(frequency_hz / 1e9)

    def total(terms: tuple[tuple[float, float, float], ...]) -> float:
        return sum(a * math.exp(-(((f - b) / c) ** 2)) for a, b, c in terms)

    k = 10 ** (total(_K_TERMS) - 0.18961 * f + 0.71147)
    alpha = total(_ALPHA_TERMS) + 0.67849 * f - 1.95537
    return float(k * rain_mm_h**alpha)


def contrast(weather: Weather, distance_m: float, *, thermal: bool) -> float:
    """Fraction of a target's contrast that survives the air between it and a camera.

    Visibility is by definition the distance at which 2% of contrast remains. Thermal
    light is taken to lose a third as much in haze (assumed; the advantage is smaller
    in dense fog). Rain affects both alike: 1.076 R^0.67 dB/km.
    """
    haze_per_m = 3.912 / weather.visibility_m * (1 / 3 if thermal else 1)
    rain_db = 1.076 * weather.rain_mm_h**0.67 * distance_m / 1000 if weather.rain_mm_h else 0.0
    light = 1.0 if thermal else weather.daylight
    return light * math.exp(-haze_per_m * distance_m) * float(10 ** (-rain_db / 10))


def wind_speed(weather: Weather) -> float:
    return math.hypot(*weather.wind_mps)
