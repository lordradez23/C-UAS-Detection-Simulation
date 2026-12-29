"""Phase 3 check: do the RF, acoustic and camera models follow their equations, and
what do weather and drone behaviour do to each sensor?

    uv run python experiments/sensor_validation.py

Rewrites the tables and figures in docs/results/phase-3. Takes under a minute.
"""

import math
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

import matplotlib.pyplot as plt
import numpy as np
from common import BLUE, INK, MUTED, ORANGE, ROOT, save, style, write_table
from scipy.optimize import brentq

from cuas.contracts import SensorKind
from cuas.detect.classifier import Evidence
from cuas.detect.tracker import TrackerSettings
from cuas.eventlog import read_events
from cuas.geometry import observe
from cuas.runner import EVENTS_FILE, run
from cuas.scenario import (
    DEFAULT_EIRP_DBM,
    DEFAULT_SIZE_M,
    DEFAULT_SOUND_DB,
    Acoustic,
    Camera,
    Platform,
    Radar,
    Rf,
    Scenario,
    Target,
    Weather,
    load_scenario,
)
from cuas.sim.acoustic import AcousticSensor, acoustic_pd, acoustic_snr_db
from cuas.sim.camera import CameraSensor, camera_pd
from cuas.sim.radar_equation import mean_snr, swerling1_pd
from cuas.sim.rf import RfSensor, rf_pd, rf_snr_db
from cuas.sim.weather import radar_rain_loss_db_per_km
from cuas.sim.world import World

OUT = ROOT / "docs/results/phase-3"
SCENARIOS = ROOT / "scenarios"
S1 = load_scenario(SCENARIOS / "s1-single-inbound.yaml")
DRONE = Platform.MULTIROTOR
TRIALS = 5000

RANGES_M: dict[SensorKind, tuple[int, ...]] = {
    SensorKind.RF: (2000, 4000, 6000, 8000, 11000, 15000, 20000),
    SensorKind.ACOUSTIC: (100, 150, 200, 250, 300, 350, 450),
    SensorKind.EO_IR: (500, 1000, 1500, 2000, 2500, 3000, 4000),
}
NAMES = {
    SensorKind.RADAR: "Radar",
    SensorKind.RF: "RF receiver",
    SensorKind.ACOUSTIC: "Microphones",
    SensorKind.EO_IR: "Camera",
}
WEATHERS = {
    "Clear day": Weather(),
    "Rain, 10 mm/h": Weather(rain_mm_h=10),
    "Heavy rain, 25 mm/h": Weather(rain_mm_h=25),
    "Fog, 500 m visibility": Weather(visibility_m=500),
    "Night": Weather(daylight=0),
    "Wind, 10 m/s": Weather(wind_mps=(10, 0)),
    "Noisy site, 60 dB": Weather(ambient_noise_db=60),
}


def theory(kind: SensorKind, range_m: float, weather: Weather) -> float:
    """Detection probability per report for a small multirotor in the open."""
    if kind is SensorKind.RADAR:
        radar = Radar()
        loss_db = 2 * range_m / 1000 * radar_rain_loss_db_per_km(9.4e9, weather.rain_mm_h)
        snr = mean_snr(radar, range_m, 0.01, radar.search_dwell_s) * 10 ** (-loss_db / 10)
        return swerling1_pd(snr, radar.false_alarm_probability)
    if kind is SensorKind.RF:
        return rf_pd(Rf(), rf_snr_db(Rf(), DEFAULT_EIRP_DBM[DRONE], range_m))
    if kind is SensorKind.ACOUSTIC:
        level = acoustic_snr_db(Acoustic(), weather, DEFAULT_SOUND_DB[DRONE], range_m)
        return acoustic_pd(Acoustic(), level)
    return camera_pd(Camera(), weather, DEFAULT_SIZE_M[DRONE], range_m)


def measured(kind: SensorKind, range_m: float) -> float:
    """Share of reports in which the simulated sensor detects a hovering drone."""
    sensor = next(s for s in S1.sensors if s.kind is kind)
    x, y, z = sensor.position
    drone = Target(
        id="d", platform=DRONE, speed_mps=0, waypoints=((x, y + range_m, z),), emitting=True
    )
    scenario = S1.model_copy(update={"targets": (drone,)})
    world = World(scenario)
    off: dict[str, Any] = {"coverage_m": 50_000}
    model: RfSensor | AcousticSensor | CameraSensor
    if kind is SensorKind.RF:
        off["rf"] = Rf(background_emitters=0)
        model = RfSensor(scenario, world, sensor.model_copy(update=off))
    elif kind is SensorKind.ACOUSTIC:
        off["acoustic"] = Acoustic(false_alarm_probability=0)
        model = AcousticSensor(scenario, world, sensor.model_copy(update=off))
    else:
        off["camera"] = Camera(false_alarm_probability=0)
        model = CameraSensor(scenario, world, sensor.model_copy(update=off))
    # At 10 s, sound from the furthest point has had time to arrive.
    return sum(bool(model.scan(10.0, 10.0)) for _ in range(TRIALS)) / TRIALS


def half_range(kind: SensorKind, weather: Weather) -> float:
    """Range at which half of reports detect the drone."""

    def excess(range_m: float) -> float:
        return theory(kind, range_m, weather) - 0.5

    return float(brentq(excess, 5, 100_000))


def plot_curves(results: dict[SensorKind, list[float]]) -> None:
    figure, panels = plt.subplots(1, 3, figsize=(10, 3.6), sharey=True, layout="constrained")
    for axes, (kind, shares) in zip(panels, results.items(), strict=True):
        ranges = RANGES_M[kind]
        scale, unit = (1, "m") if kind is SensorKind.ACOUSTIC else (1000, "km")
        fine = np.linspace(ranges[0] * 0.7, ranges[-1] * 1.05, 200)
        curve = [theory(kind, r, Weather()) for r in fine]
        axes.plot(fine / scale, curve, color=MUTED, linewidth=2, label="Equation", zorder=2)
        axes.plot(
            np.array(ranges) / scale,
            shares,
            "o",
            color=BLUE,
            markersize=9,
            markeredgecolor="white",
            markeredgewidth=1.5,
            label="Simulated sensor",
            zorder=3,
        )
        axes.set_ylim(0, 1.03)
        axes.set_xlim(left=0)
        style(axes, f"Range ({unit})", "")
        axes.set_title(NAMES[kind], loc="left", color=INK, fontsize=11)
    panels[0].set_ylabel("Detection probability per report", color=MUTED)
    panels[2].legend(frameon=False, labelcolor=INK)
    save(figure, OUT / "pd-vs-range.png")


def detection_times(scenario: Scenario) -> dict[SensorKind, list[float]]:
    """When each kind of sensor reported something in the drone's true direction."""
    with tempfile.TemporaryDirectory() as folder:
        run(scenario, Path(folder), TrackerSettings(), Evidence.NONE)
        events = list(read_events(Path(folder) / EVENTS_FILE))
    world = World(scenario)
    positions = {s.id: np.array(s.position) for s in scenario.sensors}
    found: dict[SensorKind, list[float]] = {kind: [] for kind in NAMES}
    for event in events:
        if event["type"] != "plot":
            continue
        kind, time = SensorKind(event["sensor_kind"]), event["measured_at"]
        state = world.objects[0].state_at(time)
        if state is None:
            continue
        true = observe(np.array(state[:3]) - positions[event["sensor_id"]], np.array(state[3:]))
        values = np.array(event["measurement"])
        expected = {SensorKind.RADAR: true, SensorKind.RF: true[1:2]}.get(kind, true[1:3])
        azimuth = 1 if kind is SensorKind.RADAR else 0
        error = values - expected
        error[azimuth] = math.remainder(error[azimuth], 2 * math.pi)
        limit = 4 * np.sqrt(np.diag(np.array(event["covariance"])))
        if kind is SensorKind.ACOUSTIC:
            limit = limit + math.radians(8)  # Sound points to where the drone used to be.
        if np.all(np.abs(error) < limit):
            found[kind].append(time)
    return found


def plot_timeline(cases: dict[str, tuple[Scenario, dict[SensorKind, list[float]]]]) -> None:
    figure, panels = plt.subplots(2, 2, figsize=(10, 5.4), sharey=True, layout="constrained")
    notes: dict[str, Callable[[Scenario], float]] = {
        "stops transmitting": lambda s: s.targets[0].emission_switches_s[0],
        "stops and hovers": lambda s: 1500 / s.targets[0].speed_mps,
    }
    marks = {"s3-radio-silent": "stops transmitting", "s4-stop-and-hover": "stops and hovers"}
    for axes, (title, (scenario, found)) in zip(panels.flat, cases.items(), strict=True):
        rows = list(NAMES)[::-1]
        axes.eventplot(
            [found[kind] for kind in rows],
            lineoffsets=range(len(rows)),
            linelengths=0.6,
            linewidths=1.2,
            colors=BLUE,
        )
        axes.set_yticks(range(len(rows)), [NAMES[kind] for kind in rows])
        axes.set_xlim(0, scenario.duration_s)
        axes.set_ylim(-0.6, 4.1)
        style(axes, "Time (s)", "")
        axes.grid(axis="y", visible=False)
        axes.set_title(title, loc="left", color=INK, fontsize=11)
        if scenario.name in marks:
            when = notes[marks[scenario.name]](scenario)
            axes.axvline(when, color=ORANGE, linewidth=1.5)
            axes.text(when + 2, 3.62, f"Drone {marks[scenario.name]}", color=INK, fontsize=9)
    save(figure, OUT / "who-sees-the-drone.png")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)

    results = {kind: [measured(kind, r) for r in ranges] for kind, ranges in RANGES_M.items()}
    rows: list[list[object]] = []
    for kind, shares in results.items():
        for range_m, share in zip(RANGES_M[kind], shares, strict=True):
            expected = theory(kind, range_m, Weather())
            row = (expected, share, abs(expected - share))
            rows.append([kind.value, range_m, *(f"{v:.3f}" for v in row)])
    write_table(OUT / "pd.csv", ["sensor", "range_m", "equation", "simulated", "difference"], rows)
    plot_curves(results)

    write_table(
        OUT / "weather.csv",
        ["weather", *(f"{kind.value}_m" for kind in NAMES)],
        [
            [name, *(f"{half_range(kind, weather):.0f}" for kind in NAMES)]
            for name, weather in WEATHERS.items()
        ],
    )

    titles = {
        "s1-single-inbound": "S1: flies straight in",
        "s2-fast-low": "S2: fast, low, behind a ridge",
        "s3-radio-silent": "S3: goes radio-silent",
        "s4-stop-and-hover": "S4: stops and hovers",
    }
    cases = {}
    for name, title in titles.items():
        scenario = load_scenario(SCENARIOS / f"{name}.yaml")
        cases[title] = (scenario, detection_times(scenario))
    write_table(
        OUT / "who-sees-the-drone.csv",
        ["scenario", "sensor", "detections", "first_s", "last_s"],
        [
            [scenario.name, kind.value, len(times), *(f"{t:.1f}" for t in _ends(times))]
            for scenario, found in cases.values()
            for kind, times in found.items()
        ],
    )
    plot_timeline(cases)
    for path in sorted(OUT.glob("*.csv")):
        print(f"{path.name}\n{path.read_text(encoding='utf-8')}")


def _ends(times: list[float]) -> list[float]:
    return [min(times), max(times)] if times else []


if __name__ == "__main__":
    main()
