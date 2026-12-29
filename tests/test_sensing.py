"""The tracker's beliefs, compared with the simulator under the conditions they assume."""

import math

import numpy as np
import pytest

from cuas.contracts import SensorKind, SensorSite
from cuas.detect.sensing import BELIEFS, believe
from cuas.geometry import Array
from cuas.scenario import Acoustic, Camera, Radar, Rf, Weather
from cuas.sim.acoustic import acoustic_pd, acoustic_snr_db
from cuas.sim.camera import camera_pd
from cuas.sim.radar_equation import mean_snr, swerling1_pd
from cuas.sim.rf import rf_pd, rf_snr_db

SURE = np.eye(6) * 1e-4


def site(kind: SensorKind) -> SensorSite:
    return SensorSite(
        sensor_id="s", sensor_kind=kind, position=(0, 0, 10), coverage_m=5000, period_s=1
    )


def state(range_m: float, speed: float = -20.0) -> Array:
    return np.array([0.0, range_m, 10.0, 0.0, speed, 0.0])


def simulated(kind: SensorKind, r: float) -> float:
    match kind:
        case SensorKind.RADAR:
            return swerling1_pd(mean_snr(Radar(), r, 0.01, 0.01), 1e-6)
        case SensorKind.RF:
            return rf_pd(Rf(), rf_snr_db(Rf(), 20, r))
        case SensorKind.ACOUSTIC:
            return acoustic_pd(Acoustic(), acoustic_snr_db(Acoustic(), Weather(), 75, r))
        case SensorKind.EO_IR:
            return camera_pd(Camera(), Weather(), 0.35, r)
        case _:
            raise ValueError(kind)


@pytest.mark.req("SRS-TRK-05")
@pytest.mark.parametrize(
    ("kind", "ranges"),
    [
        (SensorKind.RADAR, (2000, 3000, 4500)),
        (SensorKind.RF, (3000, 4900)),
        (SensorKind.ACOUSTIC, (150, 220, 300)),
        (SensorKind.EO_IR, (1100, 1500, 2500)),
    ],
)
def test_expected_detection_matches_the_simulator(
    kind: SensorKind, ranges: tuple[float, ...]
) -> None:
    belief = believe(site(kind))
    for r in ranges:
        # Radar needs movement; for sound, movement would change where it came from.
        x = state(r, speed=-20 if kind is SensorKind.RADAR else 0)
        pd = belief.detection_probability(belief.view(x, SURE), (0.0, 0.0))
        assert float(pd) == pytest.approx(min(simulated(kind, r), 0.95), abs=0.02)


@pytest.mark.req("SRS-TRK-05")
def test_nothing_is_expected_where_a_sensor_cannot_see() -> None:
    radar, camera = believe(site(SensorKind.RADAR)), believe(site(SensorKind.EO_IR))
    hovering = radar.view(state(1000, speed=0), SURE)
    crossing = radar.view(np.array([0, 1000.0, 10, 20, 0, 0]), SURE)
    beyond = radar.view(state(5200), SURE)
    for view in (hovering, crossing, beyond):
        assert float(radar.detection_probability(view, None)) < 0.01
    ahead = camera.view(state(800), SURE)
    assert float(camera.detection_probability(ahead, (0.0, 0.0))) > 0.9
    assert float(camera.detection_probability(ahead, (math.radians(2), 0.0))) < 0.01
    assert float(camera.detection_probability(ahead, None)) == 0


def test_uncertain_speed_gives_a_partial_chance_of_being_in_the_notch() -> None:
    radar = believe(site(SensorKind.RADAR))
    vague = np.diag([1.0, 1, 1, 25, 25, 25])
    pd = float(radar.detection_probability(radar.view(state(1000, speed=0), vague), None))
    assert 0.5 < pd < 0.8  # P(|v| > 2) = 0.69 for a 5 m/s spread


@pytest.mark.req("SRS-TRK-04")
@pytest.mark.parametrize("kind", list(BELIEFS))
def test_jacobian_matches_finite_differences(kind: SensorKind) -> None:
    belief = believe(site(kind))
    x = np.array([120.0, 260.0, 60.0, 12.0, -7.0, 2.0])
    view = belief.view(x, SURE)
    step = 1e-4
    numeric = np.array(
        [
            (belief.view(x + d, SURE).expected - belief.view(x - d, SURE).expected) / (2 * step)
            for d in np.eye(6) * step
        ]
    ).T
    # The acoustic model ignores how the delay itself changes, which is worth v / c.
    assert view.jacobian == pytest.approx(numeric, rel=0.08, abs=2e-4)


def test_sound_is_expected_from_where_the_target_was() -> None:
    belief = believe(site(SensorKind.ACOUSTIC))
    view = belief.view(np.array([0.0, 343.0, 10.0, 20.0, 0.0, 0.0]), SURE)
    assert math.tan(float(view.expected[0])) * 343 == pytest.approx(-20)


def test_slow_low_plots_nearby_are_probably_vegetation() -> None:
    radar = believe(site(SensorKind.RADAR))
    leaf, drone = [1000.0, 0.0, 0.01, 2.5], [1000.0, 0.0, 0.1, -15.0]
    densities = radar.false_density(np.array([leaf, drone]), None)
    assert densities[0] > 10 * densities[1]
