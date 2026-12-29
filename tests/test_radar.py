import math
from typing import Any

import numpy as np
import pytest
from scipy.stats import binom, poisson

from cuas.rng import stream
from cuas.scenario import Platform, Radar, Scenario, Target
from cuas.sim import signal
from cuas.sim.radar import (
    DwellRequest,
    PhysicalRadar,
    allocate_dwells,
    make_radar,
    measurement_sigma,
)
from cuas.sim.radar_equation import detection_threshold, mean_snr, swerling1_pd
from cuas.sim.shapes import SHAPES, Rotor
from cuas.sim.signal import doppler_bin, doppler_power, spectrogram, synthesise
from cuas.sim.weather import radar_rain_loss_db_per_km
from cuas.sim.world import World
from cuas.terrain import Building, Terrain

RADAR = Radar()


def drone(range_m: float, *, speed: float = 20.0, name: str = "d", **changes: Any) -> Target:
    """Closing on the radar from due north, at the radar's own height plus 50 m."""
    fields: dict[str, Any] = {
        "id": name,
        "platform": Platform.FPV,
        "rcs_m2": 0.01,
        "speed_mps": speed,
        "waypoints": ((0, range_m, 60), (0, 0, 60)) if speed else ((0, range_m, 60),),
    }
    return Target(**(fields | changes))


def radar_for(reference: Scenario, *targets: Target, **settings: Any) -> PhysicalRadar:
    sensor = reference.sensors[0]
    assert sensor.radar is not None
    sensor = sensor.model_copy(update={"radar": sensor.radar.model_copy(update=settings)})
    scenario = reference.model_copy(update={"targets": targets})
    return PhysicalRadar(scenario, World(scenario), sensor)


def test_derived_values_match_the_srs() -> None:
    assert RADAR.range_resolution_m == pytest.approx(5.0, abs=0.01)
    assert RADAR.velocity_resolution_mps == pytest.approx(1.6, abs=0.01)
    assert RADAR.max_speed_mps == pytest.approx(80, abs=0.5)
    assert RADAR.max_range_m == pytest.approx(15000, abs=20)
    assert RADAR.search_time_s == pytest.approx(0.69)


@pytest.mark.req("SRS-SEN-01")
def test_radar_equation_hand_worked_and_scaling() -> None:
    # Worked by hand for 3 km, 0.01 m^2, 10 ms: 16.0 dB (docs/analysis/feasibility.py).
    snr = mean_snr(RADAR, 3000, 0.01, 0.01)
    assert 10 * math.log10(snr) == pytest.approx(16.0, abs=0.05)
    assert mean_snr(RADAR, 6000, 0.01, 0.01) == pytest.approx(snr / 16)
    assert mean_snr(RADAR, 3000, 0.02, 0.01) == pytest.approx(snr * 2)
    assert mean_snr(RADAR, 3000, 0.01, 0.1) == pytest.approx(snr * 10)


@pytest.mark.req("SRS-SEN-01", "SRS-SEN-07")
@pytest.mark.parametrize("range_m", [2000, 2500, 3000, 3500, 4000])
def test_both_fidelity_levels_match_theory(reference: Scenario, range_m: float) -> None:
    n = 2000
    ground = math.sqrt(range_m**2 - 50**2)
    level1 = radar_for(reference, drone(ground))
    hits1 = sum(bool(level1.target_echoes(0.0)) for _ in range(n))

    speed = 12 * RADAR.velocity_resolution_mps
    rng = stream(1, "test", str(range_m))
    threshold = detection_threshold(RADAR.false_alarm_probability)
    hits2 = 0
    for _ in range(n):
        iq = synthesise(
            RADAR,
            Platform.MULTIROTOR,
            0.01,
            np.array([0.0, range_m, 0.0]),
            np.array([0.0, -speed, 0.0]),
            RADAR.search_dwell_s,
            rng,
            moving_parts=False,
        )
        hits2 += doppler_power(iq)[doppler_bin(RADAR, -speed, len(iq))] > threshold

    theory = swerling1_pd(mean_snr(RADAR, range_m, 0.01, 0.01), RADAR.false_alarm_probability)
    low, high = binom.ppf([0.0005, 0.9995], n, theory)
    assert low <= hits1 <= high
    assert low <= hits2 <= high
    assert abs(hits1 - hits2) / n <= 0.05


@pytest.mark.req("SRS-SEN-01")
def test_errors_match_their_reported_covariance(reference: Scenario) -> None:
    radar = radar_for(reference, drone(2500))
    echoes = [e for _ in range(4000) for e in radar.target_echoes(0.0)]
    distance = math.hypot(2500, 50)
    exact = [distance, 0, math.atan2(50, 2500), -20 * 2500 / distance]
    normalised = np.array([(e.measurement - exact) / e.sigma for e in echoes])
    n = len(normalised)
    assert np.all(np.abs(normalised.mean(axis=0)) < 4 / math.sqrt(n))
    assert np.all(np.abs(normalised.std(axis=0) - 1) < 4 / math.sqrt(2 * n))


def test_weaker_echoes_are_less_accurate() -> None:
    assert np.all(measurement_sigma(RADAR, 20) > measurement_sigma(RADAR, 1000))


@pytest.mark.req("SRS-SEN-02")
def test_false_alarm_count_follows_the_poisson_rate(reference: Scenario) -> None:
    radar = radar_for(reference, clutter_points=0)
    scans = 300
    count = sum(len(radar.scan(0.0, 0.0)) for _ in range(scans))
    # 1000 range cells, 100 Doppler bins, 276 beams, Pfa 1e-6, less the 2.5% notch.
    assert radar.false_alarms_per_scan == pytest.approx(26.9, abs=0.1)
    low, high = poisson.ppf([0.0005, 0.9995], radar.false_alarms_per_scan * scans)
    assert low <= count <= high


@pytest.mark.req("SRS-SEN-02")
def test_clutter_stays_put_and_outside_the_notch(reference: Scenario) -> None:
    radar = radar_for(reference, false_alarm_probability=1e-30, clutter_points=5)
    plots = [p for _ in range(1000) for p in radar.scan(0.0, 0.0)]
    # 4.55% of normally distributed speeds lie beyond two standard deviations.
    low, high = binom.ppf([0.0005, 0.9995], 5000, 0.0455)
    assert low <= len(plots) <= high
    assert all(abs(p.measurement[3]) >= 2.0 for p in plots)
    # Rounded to 50 m and about 6 degrees, plots come from only a few places.
    places = {(round(p.measurement[0] / 50), round(p.measurement[1] * 10)) for p in plots}
    assert len(places) <= 20


@pytest.mark.req("SRS-SEN-02")
@pytest.mark.parametrize(
    ("target", "seen"),
    [
        (drone(500), True),
        (drone(500, speed=0), False),  # hovering
        (drone(500, speed=1.9), False),  # drifting inside the notch
        (drone(500, waypoints=((0, 500, 60), (100, 500, 60))), False),  # crossing
        (drone(50, waypoints=((0, 50, 200), (0, 0, 200))), False),  # above the beams
        (drone(6000), False),  # out of range
    ],
)
def test_what_the_radar_cannot_see(reference: Scenario, target: Target, seen: bool) -> None:
    radar = radar_for(reference, target)
    assert any(radar.target_echoes(0.0) for _ in range(50)) is seen


def test_close_targets_merge_and_separated_ones_do_not(reference: Scenario) -> None:
    def beside(east: float) -> Target:
        return drone(500, name="e", waypoints=((east, 500, 60), (0, 0, 60)))

    def most(other: Target) -> int:
        radar = radar_for(reference, drone(500), other)
        return max(len(radar.target_echoes(0.0)) for _ in range(20))

    assert most(beside(10)) == 1  # 1 degree apart
    assert most(beside(100)) == 2  # 11 degrees apart


@pytest.mark.req("SRS-SEN-03")
def test_long_dwells_fit_in_the_time_left_after_searching() -> None:
    north_east = [DwellRequest(i, 0.1 * i, priority=float(i)) for i in range(1, 7)]
    south = DwellRequest(9, math.pi, priority=0.0)
    granted = allocate_dwells(RADAR, 1.0, [*north_east, south])
    assert [g.track_id for g in granted] == [6, 5, 4, 9]
    busiest = RADAR.search_time_s + 3 * RADAR.track_dwell_s
    assert busiest <= 1.0 < busiest + RADAR.track_dwell_s
    assert allocate_dwells(RADAR, 0.7, north_east) == []


def test_scenario_selects_the_radar_model(reference: Scenario) -> None:
    sensor = reference.sensors[0]
    assert isinstance(make_radar(reference, World(reference), sensor), PhysicalRadar)
    with pytest.raises(ValueError, match="is not a radar"):
        make_radar(reference, World(reference), reference.sensors[1])


@pytest.mark.req("SRS-SCN-06")
def test_rain_lowers_detection(reference: Scenario) -> None:
    """25 mm/h at 9.4 GHz costs 0.59 dB/km each way: 3.5 dB over 3 km out and back."""
    wet = reference.model_copy(
        update={"weather": reference.weather.model_copy(update={"rain_mm_h": 25})}
    )
    n = 3000
    loss_db = 2 * 3 * radar_rain_loss_db_per_km(RADAR.frequency_hz, 25)
    assert loss_db == pytest.approx(3.53, abs=0.02)
    for scenario, loss in ((reference, 0.0), (wet, loss_db)):
        radar = radar_for(scenario, drone(3000))
        hits = sum(bool(radar.target_echoes(0.0)) for _ in range(n))
        snr = mean_snr(RADAR, math.hypot(3000, 50), 0.01, 0.01) * 10 ** (-loss / 10)
        expected = swerling1_pd(snr, RADAR.false_alarm_probability)
        low, high = binom.interval(0.9999, n, expected)
        assert low <= hits <= high


@pytest.mark.req("SRS-SCN-05")
def test_radar_cannot_see_through_a_building(reference: Scenario) -> None:
    wall = Terrain(buildings=(Building(centre=(0, 500), size=(100, 10), height_m=80),))
    hidden = reference.model_copy(update={"terrain": wall})
    assert any(radar_for(reference, drone(1000)).target_echoes(0.0) for _ in range(20))
    assert not any(radar_for(hidden, drone(1000)).target_echoes(0.0) for _ in range(20))


def quiet(platform: Platform, duration: float, velocity: tuple[float, ...]) -> Any:
    position = np.array([300.0, 600.0, 0.0])
    rng = stream(2, "test", platform)
    return synthesise(
        RADAR, platform, 1e-9, position, np.array(velocity), duration, rng, noise=False
    )


@pytest.mark.req("SRS-SEN-07")
@pytest.mark.parametrize("blades", [2, 3])
def test_rotor_lines_are_spaced_at_the_blade_rate(
    monkeypatch: pytest.MonkeyPatch, blades: int
) -> None:
    rotor = Rotor(count=1, blades=blades, radius_m=0.12, speed_hz=95.0, blade_rcs_m2=1e-3)
    monkeypatch.setitem(SHAPES, Platform.MULTIROTOR, rotor)
    monkeypatch.setattr(signal, "SPEED_SPREAD", 0.0)
    power = doppler_power(quiet(Platform.MULTIROTOR, 1.0, (0, 0, 0)))  # 1 Hz per bin
    lines = np.zeros(len(power), dtype=bool)
    lines[:: blades * 95] = True  # positive frequencies
    lines[::-1][blades * 95 - 1 :: blades * 95] = True  # negative
    assert power[lines].sum() / power.sum() > 0.99


@pytest.mark.req("SRS-SEN-07")
def test_doppler_spread_matches_tip_speed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(signal, "SPEED_SPREAD", 0.0)
    for platform, tip in (
        (Platform.MULTIROTOR, 2 * math.pi * 0.12 * 95.0),
        # Wing root to tip: both sections at full rate, seen from 63 degrees off the wings.
        (Platform.BIRD, None),
    ):
        _, velocity, power = spectrogram(RADAR, quiet(platform, 0.2, (0, -1e-3, 0)))
        strong = velocity[power.max(axis=1) > power.max() * 1e-3]
        if tip:
            assert np.abs(strong).max() == pytest.approx(tip, abs=6)
        else:
            assert np.abs(strong).max() < 15


@pytest.mark.req("SRS-SEN-07")
def test_body_appears_at_its_radial_velocity_and_aliases_when_too_fast() -> None:
    def peak(speed: float) -> float:
        iq = synthesise(
            RADAR,
            Platform.AIRCRAFT,
            1.0,
            np.array([0.0, 1000.0, 0.0]),
            np.array([0.0, -speed, 0.0]),
            0.1,
            stream(4, "test"),
            moving_parts=False,
        )
        _, velocity, power = spectrogram(RADAR, iq)
        return float(velocity[power.sum(axis=1).argmax()])

    assert peak(20) == pytest.approx(-20, abs=1.5)
    assert peak(100) == pytest.approx(-100 + 2 * RADAR.max_speed_mps, abs=1.5)
