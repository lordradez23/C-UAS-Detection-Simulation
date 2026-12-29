"""Does a classifier trained only on simulated echoes work on real ones (SRS-CLS-05, E7)?

    uv run --group train python experiments/real_radar_test.py DATA.mat    # a few minutes

DATA.mat (1.5 GB, CC BY 4.0) is version 1.0 of the 77 GHz drone, bird and human
measurements by Karlsson, Jansson and Hämäläinen: https://zenodo.org/records/5511912.
Version 2.0 holds the same data in a format that can run code when opened, so avoid it.

That radar is unlike the simulated one: it looks for 9 ms while its beam sweeps past, and
can only measure velocities to +-16.6 m/s before they fold over. The live classifier
therefore cannot be used. A new one is trained on echoes simulated for that radar.

Rules, fixed before the first score was seen:

* signal strength, noise and beam shape come from the corner reflector alone;
* shapes, sizes and speeds are those assumed everywhere else in this project;
* nothing about real drones or birds is used in training on simulated data.

Added after the first score, which stands: the control without moving parts, the figure, and
a check with 7 dB less noise. The figure shows that the reflector overstates the noise by
about that much, probably because so strong an echo raises its own surroundings.
"""

import argparse
import math
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, replace
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from common import BLUE, INK, MUTED, ORANGE, ROOT, save, style, write_table
from numpy.typing import NDArray
from scipy.io import loadmat
from sklearn.ensemble import RandomForestClassifier
from sklearn.model_selection import StratifiedGroupKFold

from cuas.geometry import Array
from cuas.population import DRONES, RCS_M2, SPEED
from cuas.rng import stream
from cuas.scenario import Platform, Radar
from cuas.sim.radar_equation import mean_snr
from cuas.sim.shapes import random_shape
from cuas.sim.signal import ComplexArray, synthesise

OUT = ROOT / "docs/results/phase-5"
RADAR = Radar(frequency_hz=77e9, pulse_rate_hz=17e3, bandwidth_hz=160e6)
SWEEPS = 256
NOISE_ERROR_DB = 7.0  # seen in the figure
USED = slice(53, 203)  # sweeps used by the authors of the data
REFLECTOR_M2 = 100.0
EXAMPLES = 16_000
RANGE_M = (7.0, 150.0)
BIRDS = (
    "seagull",
    "black-headed gull",
    "seagull and black-headed gull",
    "heron",
    "pigeon",
    "raven",
)
HUMANS = ("human_walk", "human_run")
FEATURES = (
    "body_db",
    "excess_1_to_4",
    "excess_4_to_8",
    "excess_beyond_8",
    "floor_below_body",
    "lopsidedness",
    "line_contrast",
    "flashing",
)
Labels = NDArray[np.int64]


@dataclass(frozen=True)
class Measurements:
    kind: NDArray[np.str_]
    echo: ComplexArray  # (segment, sweep), centre range cell only
    group: Labels  # which continuous measurement each segment belongs to
    range_m: Array


@dataclass(frozen=True)
class Calibration:
    """Straight lines in log range, fitted to the corner reflector, and its beam shape."""

    snr: Array  # log10 of signal to noise per sweep, for 1 m^2
    noise: Array  # log10 of noise power per sweep
    beam: Array  # amplitude across the 256 sweeps

    def snr_at(self, range_m: float) -> float:
        return float(10 ** np.polyval(self.snr, math.log10(range_m)))

    def noise_at(self, range_m: Array) -> Array:
        return np.asarray(10 ** np.polyval(self.noise, np.log10(range_m)), dtype=np.float64)


def load(path: Path) -> tuple[Measurements, Measurements]:
    """Targets, and the corner reflector. Segments cut off by the edge of view are left out."""
    kinds, echoes, groups, ranges = [], [], [], []
    for index, row in enumerate(loadmat(path)["data"]):
        whole = np.ravel(row[5]) == 0
        segments = np.asarray(row[1]).T.reshape(-1, 5, SWEEPS)[whole]
        kinds += [str(np.ravel(row[0])[0])] * len(segments)
        groups += [index] * len(segments)
        echoes.append(segments[:, 2].astype(np.complex128))
        ranges.append(np.ravel(row[2])[whole].astype(np.float64))
    everything = Measurements(
        np.array(kinds), np.concatenate(echoes), np.array(groups), np.concatenate(ranges)
    )

    def only(chosen: NDArray[np.bool_]) -> Measurements:
        e = everything
        return Measurements(e.kind[chosen], e.echo[chosen], e.group[chosen], e.range_m[chosen])

    reflector = everything.kind == "CR"
    return only(~reflector), only(reflector)


def spectra(echo: ComplexArray) -> Array:
    """Power against velocity for each segment; white noise keeps its power per sweep."""
    window = np.hanning(echo[:, USED].shape[1])
    power = np.abs(np.fft.fft(echo[:, USED] * window, axis=1)) ** 2
    return np.asarray(power / np.sum(window**2), dtype=np.float64)


def calibrate(reflector: Measurements) -> Calibration:
    power = np.abs(reflector.echo) ** 2
    # In noise alone, 30% of spectrum bins lie below 0.357 of the mean.
    noise = np.percentile(spectra(reflector.echo), 30, axis=1) / 0.357
    log_range = np.log10(reflector.range_m)
    snr = np.log10(power.max(axis=1) / noise / REFLECTOR_M2)
    beam = np.median(power / power.max(axis=1, keepdims=True), axis=0)
    return Calibration(
        np.polyfit(log_range, snr, 1), np.polyfit(log_range, np.log10(noise), 1), np.sqrt(beam)
    )


def describe(echo: ComplexArray) -> Array:
    """Features of segments whose noise power per sweep is 1. Range is not among them."""
    power = spectra(echo)
    bins = power.shape[1]
    peak = power.argmax(axis=1)
    centred = power[np.arange(len(power))[:, None], (peak[:, None] + np.arange(bins)) % bins]
    velocity = np.fft.fftfreq(bins, 1 / RADAR.pulse_rate_hz) * RADAR.wavelength_m / 2
    away = np.abs(velocity)

    def excess(low: float, high: float) -> Array:
        band = centred[:, (away > low) & (away <= high)].mean(axis=1)
        return np.asarray(np.log10(np.maximum(band - 1, 0.01)), dtype=np.float64)

    far = away > 4
    level = 10 * np.log10(centred[:, far].mean(axis=1))
    sides = [centred[:, far & (velocity * sign > 0)].mean(axis=1) for sign in (1, -1)]
    body = 10 * np.log10(centred[:, 0])
    # Power over time once the body and everything within 4 m/s of it are removed.
    used = echo[:, USED]
    fourier = np.fft.fft(used, axis=1)
    shifted = fourier[np.arange(len(used))[:, None], (peak[:, None] + np.arange(bins)) % bins]
    shifted[:, ~far] = 0
    over_time = np.abs(np.fft.ifft(shifted, axis=1)) ** 2
    slices = over_time.reshape(len(used), 15, 10).mean(axis=2)
    return np.column_stack(
        [
            body,
            excess(1, 4),
            excess(4, 8),
            excess(8, 1e3),
            body - level,
            np.abs(np.log(sides[0] / sides[1])),
            centred[:, far].std(axis=1) / centred[:, far].mean(axis=1),
            slices.std(axis=1) / slices.mean(axis=1),
        ]
    )


def simulate(job: tuple[int, Calibration, bool]) -> tuple[ComplexArray, int]:
    """One segment of an object used once, and whether it is a drone.

    The last item of ``job`` says whether rotors and wings are simulated at all.
    """
    seed, calibration, moving_parts = job
    rng = stream(seed, "77 GHz example")
    drone = seed % 2 == 0
    platform = DRONES[int(rng.integers(len(DRONES)))] if drone else Platform.BIRD
    distance = math.exp(rng.uniform(*np.log(RANGE_M)))
    bearing, heading = rng.uniform(0, 2 * math.pi, 2)
    elevation = rng.uniform(0, 0.6)
    position = distance * np.array(
        [
            math.cos(elevation) * math.sin(bearing),
            math.cos(elevation) * math.cos(bearing),
            math.sin(elevation),
        ]
    )
    speed = rng.uniform(*SPEED[platform])
    if platform is Platform.MULTIROTOR and rng.random() < 0.3:
        speed = 0.0
    velocity = np.array([speed * math.sin(heading), speed * math.cos(heading), 0.0])
    echo = synthesise(
        RADAR,
        platform,
        math.exp(rng.uniform(*np.log(RCS_M2[platform]))),
        position,
        velocity,
        SWEEPS / RADAR.pulse_rate_hz,
        rng,
        noise=False,
        shape=random_shape(platform, rng, flapping=bool(rng.random() < 0.7)),
        moving_parts=moving_parts,
    )
    assumed = mean_snr(RADAR, distance, 1.0, 1 / RADAR.pulse_rate_hz)
    echo *= math.sqrt(calibration.snr_at(distance) / assumed) * calibration.beam
    echo += rng.normal(0, math.sqrt(0.5), (SWEEPS, 2)) @ np.array([1, 1j])
    return echo, int(drone)


def forest() -> RandomForestClassifier:
    return RandomForestClassifier(
        n_estimators=200, min_samples_leaf=20, class_weight="balanced", random_state=1, n_jobs=-1
    )


def balanced(called: Labels, truth: Labels) -> float:
    return float(np.mean([np.mean(called[truth == c] == c) for c in (0, 1)]))


def interval(called: Labels, truth: Labels, group: Labels) -> tuple[float, float]:
    """95% limits from resampling whole measurements within each class."""
    rng = np.random.default_rng(1)
    shares = []
    for c in (0, 1):
        members = [called[group == g] == c for g in np.unique(group[truth == c])]
        right = np.array([m.sum() for m in members])
        size = np.array([len(m) for m in members])
        picks = rng.integers(len(members), size=(2000, len(members)))
        shares.append(right[picks].sum(axis=1) / size[picks].sum(axis=1))
    low, high = np.percentile(np.mean(shares, axis=0), [2.5, 97.5])
    return float(low), float(high)


def typical(echo: ComplexArray) -> Array:
    """Median spectrum in dB, strongest bin in the middle."""
    power = spectra(echo)
    bins = power.shape[1]
    places = power.argmax(axis=1)[:, None] + np.arange(bins) - bins // 2
    centred = power[np.arange(len(power))[:, None], places % bins]
    return np.asarray(10 * np.log10(np.median(centred, axis=0)), dtype=np.float64)


def plot_spectra(real: ComplexArray, truth: Labels, made: ComplexArray, label: Labels) -> None:
    figure, panels = plt.subplots(1, 2, figsize=(8.4, 3.8), sharey=True, layout="constrained")
    bins = USED.stop - USED.start
    velocity = (np.arange(bins) - bins // 2) * (RADAR.pulse_rate_hz / bins * RADAR.wavelength_m / 2)
    for axes, title, echo, drone in (
        (panels[0], "Simulated", made, label),
        (panels[1], "Real", real, truth),
    ):
        for value, name, colour in ((1, "Drones", BLUE), (0, "Birds", ORANGE)):
            axes.plot(velocity, typical(echo[drone == value]), color=colour, lw=2, label=name)
        style(axes, "Velocity relative to the body (m/s)", "")
        axes.set_title(title, color=INK, loc="left")
        axes.axhline(-1.6, color=MUTED, linewidth=1, linestyle=(0, (4, 4)))
    panels[0].set_ylabel("Typical power above noise (dB)", color=MUTED)
    panels[0].annotate(
        "noise", (16, -1.6), (0, -13), textcoords="offset points", color=MUTED, ha="right"
    )
    panels[1].legend(frameon=False, labelcolor=INK)
    save(figure, OUT / "real-radar-spectra.png")


def main() -> None:
    parser = argparse.ArgumentParser(description="Test simulated echoes against real ones")
    parser.add_argument("data", type=Path)
    targets, reflector = load(parser.parse_args().data)
    calibration = calibrate(reflector)
    print(
        f"reflector: signal falls as range^{calibration.snr[0]:.1f}, "
        f"1 m^2 at 50 m gives {10 * math.log10(calibration.snr_at(50)):.0f} dB per sweep"
    )

    less = np.array([0, NOISE_ERROR_DB / 10])
    quieter = replace(
        calibration,
        snr=calibration.snr + less,
        noise=calibration.noise - less,
    )
    seeds = range(500_000, 500_000 + EXAMPLES)
    with ProcessPoolExecutor() as pool:
        moving, still, quiet = (
            list(pool.map(simulate, [(seed, c, parts) for seed in seeds], chunksize=50))
            for c, parts in ((calibration, True), (calibration, False), (quieter, True))
        )
    label = np.array([drone for _, drone in moving])
    examples = np.array([echo for echo, _ in moving])
    from_simulation = forest().fit(describe(examples), label)
    from_still = forest().fit(describe(np.array([echo for echo, _ in still])), label)
    from_quiet = forest().fit(describe(np.array([echo for echo, _ in quiet])), label)

    noise = calibration.noise_at(targets.range_m)
    echo = targets.echo / np.sqrt(noise)[:, None]
    inputs = describe(echo)
    human = np.isin(targets.kind, HUMANS)
    truth = (~np.isin(targets.kind, BIRDS)).astype(np.int64)[~human]
    real, group, kind = inputs[~human], targets.group[~human], targets.kind[~human]
    simulated_call = from_simulation.predict(real)

    # The best this method could do: trained on other measurements of the same real targets.
    real_call = np.zeros_like(truth)
    folds = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=1)
    for training, testing in folds.split(real, truth, group):
        real_call[testing] = forest().fit(real[training], truth[training]).predict(real[testing])

    rows: list[list[object]] = []
    for name, called in (
        ("simulated echoes", simulated_call),
        ("simulated, nothing moving", from_still.predict(real)),
        (
            "simulated, 7 dB less noise",
            from_quiet.predict(describe(echo[~human] * 10 ** (NOISE_ERROR_DB / 20))),
        ),
        ("real echoes", real_call),
    ):
        low, high = interval(called, truth, group)
        shares = [np.mean(called[truth == c] == c) for c in (1, 0)]
        rows.append([name, *(f"{v:.3f}" for v in (balanced(called, truth), low, high, *shares))])
        print(rows[-1])
    write_table(
        OUT / "real-radar.csv",
        ["trained_on", "balanced_accuracy", "ci_low", "ci_high", "drones_right", "birds_right"],
        rows,
    )
    rows = [
        [k, len(set(group[kind == k])), int(np.sum(kind == k))]
        + [f"{np.mean(c[kind == k] == truth[kind == k]):.3f}" for c in (simulated_call, real_call)]
        for k in np.unique(kind)
    ]
    write_table(
        OUT / "real-radar-by-target.csv",
        ["target", "measurements", "segments", "trained_on_simulated", "trained_on_real"],
        rows,
    )
    plot_spectra(echo[~human], truth, examples, label)
    called_drone = np.mean(from_simulation.predict(inputs[human]))
    print(f"people called drones when trained on simulated echoes: {called_drone:.3f}")


if __name__ == "__main__":
    main()
