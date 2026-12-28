import pytest

from cuas.scenario import Weather
from cuas.sim.weather import contrast, radar_rain_loss_db_per_km


@pytest.mark.req("SRS-SCN-06")
@pytest.mark.parametrize(
    ("ghz", "rain", "db_per_km"),
    # Tabulated coefficients of ITU-R P.838-3, horizontal, 10 GHz: k = 0.01217, alpha = 1.2571.
    [(10, 1, 0.01217), (10, 25, 0.01217 * 25**1.2571), (10, 0, 0.0)],
)
def test_rain_loss_matches_the_itu_table(ghz: float, rain: float, db_per_km: float) -> None:
    assert radar_rain_loss_db_per_km(ghz * 1e9, rain) == pytest.approx(db_per_km, rel=0.01)


@pytest.mark.req("SRS-SCN-06")
def test_contrast_follows_the_definition_of_visibility() -> None:
    haze = Weather(visibility_m=2000)
    assert contrast(haze, 2000, thermal=False) == pytest.approx(0.02, abs=1e-4)
    assert contrast(haze, 2000, thermal=True) == pytest.approx(0.02 ** (1 / 3), rel=1e-3)


@pytest.mark.req("SRS-SCN-06")
def test_darkness_blinds_only_the_visible_channel() -> None:
    night = Weather(daylight=0)
    assert contrast(night, 500, thermal=False) == 0
    assert contrast(night, 500, thermal=True) > 0.9


def test_rain_reduces_contrast() -> None:
    dry, wet = Weather(), Weather(rain_mm_h=10)
    ratio = contrast(wet, 1000, thermal=True) / contrast(dry, 1000, thermal=True)
    assert ratio == pytest.approx(10 ** (-1.076 * 10**0.67 / 10))
