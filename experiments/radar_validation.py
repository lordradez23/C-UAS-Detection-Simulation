"""Experiment E1: are the radar models right, and what do they imply for range?

    uv run python experiments/radar_validation.py            # about 5 minutes on 4 cores
    uv run python experiments/radar_validation.py --figures  # redraw from saved tables

Rewrites the tables and figures in docs/results/phase-2.
"""

import argparse
import csv
import math
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

import matplotlib
import numpy as np

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.axes import Axes
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.figure import Figure
from scipy.stats import chi2, norm

from cuas.evaluate.report import score
from cuas.rng import stream
from cuas.runner import EVENTS_FILE, run
from cuas.scenario import Platform, Radar, Scenario, load_scenario
from cuas.sim.radar import PhysicalRadar
from cuas.sim.radar_equation import detection_threshold, mean_snr, swerling1_pd
from cuas.sim.signal import doppler_bin, doppler_power, spectrogram, synthesise
from cuas.sim.world import World

ROOT = Path(__file__).parent.parent
OUT = ROOT / "docs/results/phase-2"
S1 = load_scenario(ROOT / "scenarios/s1-single-inbound.yaml")

TRIALS = 5000
RANGES_M = (1500, 2000, 2500, 3000, 3500, 4000, 5000)
RUNS = 385  # SRS section 7.3
FIRST_SEED = 1000
FALSE_TRACK_HOURS = 20

BLUE, ORANGE, AQUA = "#257de0", "#f47230", "#00b894"
INK, MUTED, GRID = "#191919", "#666666", "#e6e6e6"


def write_table(name: str, header: list[str], rows: list[list[object]]) -> None:
    with (OUT / name).open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)


def with_target(speed: float, start_m: float, end_m: float, duration_s: float) -> Scenario:
    """S1 with a 0.01 m^2 drone flying due south towards the site at radar height."""
    target = S1.targets[0].model_copy(
        update={
            "platform": Platform.FPV,
            "rcs_m2": 0.01,
            "speed_mps": speed,
            "waypoints": ((0.0, start_m, 100.0), (0.0, end_m, 100.0)),
        }
    )
    return S1.model_copy(update={"targets": (target,), "duration_s": duration_s})


def measured_pd(range_m: float) -> tuple[float, float, float, float]:
    """SNR in dB, then Pd from the L1 model, L2 at a bin centre, and L2 at any velocity."""
    radar = Radar()
    height = 100.0 - S1.sensors[0].position[2]
    ground = math.sqrt(range_m**2 - height**2)
    scenario = with_target(20.0, ground, 0.0, 1.0)
    level1 = PhysicalRadar(scenario, World(scenario), S1.sensors[0])
    hits1 = sum(bool(level1.target_echoes(0.0)) for _ in range(TRIALS))

    threshold = detection_threshold(radar.false_alarm_probability)
    pulses = round(radar.search_dwell_s * radar.pulse_rate_hz)
    position = np.array([0.0, range_m, 0.0])
    rng = stream(1, "radar validation", str(range_m))

    def hit(speed: float) -> bool:
        iq = synthesise(
            radar,
            Platform.MULTIROTOR,
            0.01,
            position,
            np.array([0.0, -speed, 0.0]),
            radar.search_dwell_s,
            rng,
            moving_parts=False,
        )
        return bool(doppler_power(iq)[doppler_bin(radar, -speed, pulses)] > threshold)

    centred = 12 * radar.velocity_resolution_mps
    hits2 = sum(hit(centred) for _ in range(TRIALS))
    anywhere = sum(hit(speed) for speed in rng.uniform(5, 40, TRIALS))
    snr = mean_snr(radar, range_m, 0.01, radar.search_dwell_s)
    return 10 * math.log10(snr), hits1 / TRIALS, hits2 / TRIALS, anywhere / TRIALS


def confirmation_range(job: tuple[int, int]) -> float:
    """Ground range at first confirmation, or 0 if the drone was never tracked."""
    speed, seed = job
    duration = round(3000 / speed)
    scenario = with_target(speed, 5000.0, 0.0, duration).model_copy(update={"seed": seed})
    with tempfile.TemporaryDirectory() as folder:
        run(scenario, Path(folder))
        return score(Path(folder) / EVENTS_FILE).first_confirmed_range_m or 0.0


def false_tracks(seed: int) -> int:
    """Confirmed tracks in one simulated hour of empty sky."""
    scenario = S1.model_copy(
        update={"targets": (), "sensors": S1.sensors[:1], "duration_s": 3600.0, "seed": seed}
    )
    with tempfile.TemporaryDirectory() as folder:
        run(scenario, Path(folder))
        return score(Path(folder) / EVENTS_FILE).false_tracks


def wilson(successes: int, n: int) -> tuple[float, float]:
    z = float(norm.ppf(0.975))
    p = successes / n
    centre = (p + z**2 / (2 * n)) / (1 + z**2 / n)
    half = z / (1 + z**2 / n) * math.sqrt(p * (1 - p) / n + z**2 / (4 * n**2))
    return centre - half, centre + half


def poisson_interval(count: int, exposure: float) -> tuple[float, float]:
    low = float(chi2.ppf(0.025, 2 * count)) / 2 if count else 0.0
    return low / exposure, float(chi2.ppf(0.975, 2 * count + 2)) / 2 / exposure


def style(axes: Axes, xlabel: str, ylabel: str) -> None:
    axes.set_xlabel(xlabel, color=MUTED)
    axes.set_ylabel(ylabel, color=MUTED)
    axes.tick_params(colors=MUTED, length=0)
    axes.grid(color=GRID, linewidth=0.8)
    axes.set_axisbelow(True)
    for side in axes.spines.values():
        side.set_visible(False)


def save(figure: Figure, name: str) -> None:
    figure.savefig(OUT / name, dpi=200, bbox_inches="tight", facecolor="white")
    plt.close(figure)


def plot_pd(results: list[tuple[float, float]]) -> None:
    radar = Radar()
    figure, axes = plt.subplots(figsize=(7, 4.2))
    fine = np.linspace(1200, 5200, 200)
    theory = [
        swerling1_pd(mean_snr(radar, r, 0.01, radar.search_dwell_s), radar.false_alarm_probability)
        for r in fine
    ]
    axes.plot(fine / 1000, theory, color=MUTED, linewidth=2, label="Theory (Swerling 1)", zorder=2)
    x = np.array(RANGES_M) / 1000
    level1, level2 = [r[0] for r in results], [r[1] for r in results]
    ring: dict[str, Any] = {"markeredgecolor": "white", "markeredgewidth": 1.5, "linestyle": "none"}
    axes.plot(x - 0.03, level1, "o", color=BLUE, markersize=9, label="L1 model", zorder=3, **ring)
    axes.plot(
        x + 0.03, level2, "s", color=ORANGE, markersize=9, label="L2 signal", zorder=3, **ring
    )
    axes.set_ylim(0, 1.03)
    style(axes, "Range (km)", "Detection probability per scan")
    axes.legend(frameon=False, labelcolor=INK)
    axes.set_title("Both radar models follow theory (0.01 m² drone)", loc="left", color=INK)
    save(figure, "pd-vs-range.png")


def plot_ranges(ranges: dict[int, list[float]]) -> None:
    figure, axes = plt.subplots(figsize=(7, 4.2))
    for (speed, values), colour in zip(ranges.items(), (BLUE, ORANGE), strict=True):
        x = np.sort(values)[::-1] / 1000
        y = np.arange(1, len(x) + 1) / len(x) * 100
        axes.step(x, y, where="post", color=colour, linewidth=2, label=f"{speed} m/s")
    axes.axhline(90, color=MUTED, linewidth=1)
    axes.text(4.95, 91.5, "90% required", color=MUTED, fontsize=9)
    for limit, name, level in (
        (3.0, "3.0 km\ntarget", 30),
        (2.7, "2.7 km\ntarget", 8),
    ):
        axes.axvline(limit, color=MUTED, linewidth=1, linestyle=(0, (4, 3)))
        axes.text(limit - 0.03, level, name, color=MUTED, fontsize=9)
    axes.set_xlim(5.0, 2.1)
    axes.set_ylim(0, 103)
    style(axes, "Ground range of the approaching drone (km)", "Runs with a confirmed track (%)")
    axes.legend(frameon=False, labelcolor=INK, loc="center left", title="Drone speed")
    axes.set_title("How far out is the drone confirmed? (0.01 m²)", loc="left", color=INK)
    save(figure, "confirmation-range.png")


def plot_signatures() -> None:
    radar = Radar()
    ramp = LinearSegmentedColormap.from_list("blue", ["#ffffff", "#9cc6f5", BLUE, "#0d3566"])
    figure, panels = plt.subplots(1, 2, figsize=(9, 4), sharey=True, layout="constrained")
    cases = (
        (Platform.MULTIROTOR, 0.01, "Multirotor: rotors spread energy ±71 m/s"),
        (Platform.BIRD, 0.005, "Bird: energy stays near the body speed"),
    )
    for axes, (platform, rcs, title) in zip(panels, cases, strict=True):
        iq = synthesise(
            radar,
            platform,
            rcs,
            np.array([120.0, 270.0, 40.0]),
            np.array([0.0, -12.0, 0.0]),
            radar.track_dwell_s,
            stream(3, "signature figure", platform),
        )
        times, velocities, power = spectrogram(radar, iq)
        level = 10 * np.log10(power)
        image = axes.pcolormesh(
            times * 1000, velocities, level, cmap=ramp, vmin=5, vmax=50, rasterized=True
        )
        style(axes, "Time in dwell (ms)", "")
        axes.grid(False)
        axes.set_title(title, loc="left", color=INK, fontsize=11)
    panels[0].set_ylabel("Radial velocity (m/s)", color=MUTED)
    bar = figure.colorbar(image, ax=panels, label="Power above noise (dB)")
    bar.outline.set_visible(False)
    save(figure, "micro-doppler.png")


def read_table(name: str) -> list[dict[str, str]]:
    with (OUT / name).open(newline="", encoding="utf-8") as file:
        return list(csv.DictReader(file))


def draw() -> None:
    """Every figure, using only the saved tables."""
    plot_pd([(float(r["l1"]), float(r["l2"])) for r in read_table("pd.csv")])
    runs = read_table("confirmation-range-runs.csv")
    plot_ranges({speed: [float(r[f"range_m_at_{speed}_mps"]) for r in runs] for speed in (20, 40)})
    plot_signatures()


def simulate() -> None:
    radar = Radar()
    with ProcessPoolExecutor() as pool:
        results = list(pool.map(measured_pd, RANGES_M))
        seeds = range(FIRST_SEED, FIRST_SEED + RUNS)
        ranges = {
            speed: list(pool.map(confirmation_range, [(speed, s) for s in seeds], chunksize=8))
            for speed in (20, 40)
        }
        hours = list(pool.map(false_tracks, range(FIRST_SEED, FIRST_SEED + FALSE_TRACK_HOURS)))

    rows: list[list[object]] = []
    for range_m, (snr, level1, level2, anywhere) in zip(RANGES_M, results, strict=True):
        theory = swerling1_pd(10 ** (snr / 10), radar.false_alarm_probability)
        cells = [f"{v:.3f}" for v in (theory, level1, level2, abs(level1 - level2), anywhere)]
        rows.append([range_m, f"{snr:.1f}", *cells])
    write_table(
        "pd.csv",
        ["range_m", "snr_db", "theory", "l1", "l2", "l1_l2_difference", "l2_any_velocity"],
        rows,
    )

    rows = []
    for (speed, values), required in zip(ranges.items(), (3000.0, 2700.0), strict=True):
        met = sum(v >= required for v in values)
        low, high = wilson(met, RUNS)
        tenth, middle = np.percentile(values, [10, 50])
        shares = [f"{v:.3f}" for v in (met / RUNS, low, high)]
        rows.append([f"{speed:g}", RUNS, f"{required:g}", *shares, f"{tenth:.0f}", f"{middle:.0f}"])
    write_table(
        "confirmation-range.csv",
        [
            "speed_mps",
            "runs",
            "required_m",
            "share_meeting",
            "ci_low",
            "ci_high",
            "exceeded_by_90pct_m",
            "median_m",
        ],
        rows,
    )

    write_table(
        "confirmation-range-runs.csv",
        ["seed", *(f"range_m_at_{speed}_mps" for speed in ranges)],
        [[seed, *values] for seed, *values in zip(seeds, *ranges.values(), strict=True)],
    )

    count = sum(hours)
    low, high = poisson_interval(count, FALSE_TRACK_HOURS)
    rate = count / FALSE_TRACK_HOURS
    write_table(
        "false-tracks.csv",
        ["hours", "false_tracks", "per_hour", "ci_low", "ci_high"],
        [[FALSE_TRACK_HOURS, count, f"{rate:.2f}", f"{low:.2f}", f"{high:.2f}"]],
    )

    for name in ("pd.csv", "confirmation-range.csv", "false-tracks.csv"):
        print(f"{name}\n{(OUT / name).read_text(encoding='utf-8')}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Experiment E1: radar validation")
    parser.add_argument("--figures", action="store_true", help="redraw figures only")
    if not parser.parse_args().figures:
        OUT.mkdir(parents=True, exist_ok=True)
        simulate()
    draw()


if __name__ == "__main__":
    main()
