"""Phase 5 check: can the system tell drones from birds, and with what evidence?

    uv run python experiments/classification.py            # about 15 minutes on 4 cores
    uv run python experiments/classification.py --figures  # redraw from saved tables

Uses only objects and seeds that training never saw. A small preliminary version of
experiment E4, which Phase 7 runs in full.
"""

import argparse
import math
import tempfile
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from itertools import groupby, pairwise
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from classifier_examples import SITE, example_dwell
from common import AQUA, BLUE, INK, MUTED, ORANGE, ROOT, read_table, save, style, write_table

from cuas.contracts import ObjectClass
from cuas.detect.classifier import Evidence
from cuas.detect.features import SIGNATURE_FEATURES, signature_features
from cuas.detect.fusion import FusionSettings
from cuas.detect.models import CLASSES, load_forest, load_network
from cuas.evaluate.identity import identify
from cuas.population import random_traffic
from cuas.runner import EVENTS_FILE, run
from cuas.scenario import load_scenario

OUT = ROOT / "docs/results/phase-5"
TEST_DWELLS = range(300_000, 306_000)
TEST_RUNS = range(30_000, 30_100)
SHIPPED = {
    "S1": "s1-single-inbound",
    "S2": "s2-fast-low",
    "S3": "s3-radio-silent",
    "S4": "s4-stop-and-hover",
    "S5": "s5-birds-only",
    "S6": "s6-through-a-flock",
    "S7": "s7-five-drones",
}
SHIPPED_SEEDS = range(31_000, 31_005)
RANDOM = "random"
AGES_S = (1, 5, 10, 20, 40)
JUDGED_AT_S = 10  # SRS-PRF-05
BANDS_M = (0, 1000, 1500, 2000, 3000, 5000)
NAMES = {
    Evidence.MOTION: "Motion only",
    Evidence.SIGNATURE: "Radar signature only",
    Evidence.BOTH: "Both",
}
COLOURS = {Evidence.MOTION: ORANGE, Evidence.SIGNATURE: AQUA, Evidence.BOTH: BLUE}
DRONE, BIRD = ObjectClass.DRONE, ObjectClass.BIRD


def judge_dwell(seed: int) -> list[object]:
    """Range, true class, and whether each model names it correctly.

    Last, what the network says of the same object with rotors and wings held still.
    """
    axis, power, kind, distance = example_dwell(seed)
    forest = load_forest("signature-features", SIGNATURE_FEATURES)
    network = load_network("signature-network")
    first = int(forest(signature_features(axis, power)[None])[0].argmax())
    second = int(network(power).argmax())
    frozen = int(network(example_dwell(seed, moving_parts=False)[1]).argmax())
    return [
        round(distance),
        CLASSES[kind],
        int(first == kind),
        int(second == kind),
        CLASSES[frozen],
    ]


Job = tuple[str, Evidence, int]


def judge_run(job: Job) -> list[list[object]]:
    """Class probabilities of every track at a few ages."""
    group, evidence, seed = job
    scenario = (
        random_traffic(SITE, seed)
        if group == RANDOM
        else load_scenario(ROOT / f"scenarios/{SHIPPED[group]}.yaml").model_copy(
            update={"seed": seed}
        )
    )
    with tempfile.TemporaryDirectory() as folder:
        run(scenario, Path(folder), FusionSettings(), evidence)
        samples = identify(Path(folder) / EVENTS_FILE)
    rows: list[list[object]] = []
    for sample in samples:
        if sample.confirmed_s in AGES_S:
            age = round(sample.confirmed_s)
            track = sample.track
            distance = math.dist(track.state[:3], (0, 0, 10))
            chances = [f"{track.class_probabilities[c]:.4f}" for c in ObjectClass]
            rows.append(
                [
                    group,
                    evidence,
                    seed,
                    track.track_id,
                    sample.target_id,
                    sample.object_class,
                    age,
                    round(distance),
                    *chances,
                ]
            )
    return rows


def simulate() -> None:
    jobs: list[Job] = [(RANDOM, e, seed) for e in NAMES for seed in TEST_RUNS]
    jobs += [(s, e, seed) for s in SHIPPED for e in NAMES for seed in SHIPPED_SEEDS]
    with ProcessPoolExecutor() as pool:
        dwells = list(pool.map(judge_dwell, TEST_DWELLS, chunksize=100))
        tracks = [row for rows in pool.map(judge_run, jobs) for row in rows]
    write_table(
        OUT / "dwells.csv", ["range_m", "true_class", "features", "network", "if_still"], dwells
    )
    write_table(
        OUT / "tracks.csv",
        ["group", "evidence", "seed", "track", "object", "true_class", "age_s", "range_m"]
        + [f"p_{c}" for c in ObjectClass],
        tracks,
    )


Row = dict[str, str]


def called(row: Row) -> str:
    return max(ObjectClass, key=lambda c: float(row[f"p_{c}"]))


def balanced(rows: list[Row], rng: np.random.Generator | None = None) -> float:
    """Mean of the share of drones called drones and of birds called birds."""
    shares = []
    for kind in (DRONE, BIRD):
        right = np.array([called(r) == kind for r in rows if r["true_class"] == kind])
        if len(right) == 0:
            return math.nan
        shares.append(float(right.mean()))
    return float(np.mean(shares))


def with_interval(rows: list[Row]) -> tuple[float, float, float]:
    """Balanced accuracy, and 95% limits from resampling whole runs."""
    by_run = [list(g) for _, g in groupby(rows, key=lambda r: (r["group"], r["seed"]))]
    rng = np.random.default_rng(1)
    repeats = [
        balanced([r for i in rng.integers(len(by_run), size=len(by_run)) for r in by_run[i]])
        for _ in range(400)
    ]
    low, high = np.nanpercentile(repeats, [2.5, 97.5])
    return balanced(rows), float(low), float(high)


def birds_called_drones(rows: list[Row]) -> float:
    birds = [called(r) == DRONE for r in rows if r["true_class"] == BIRD]
    return float(np.mean(birds)) if birds else math.nan


def drones_called_drones(rows: list[Row]) -> float:
    drones = [called(r) == DRONE for r in rows if r["true_class"] == DRONE]
    return float(np.mean(drones)) if drones else math.nan


def compare(tracks: list[Row]) -> list[list[object]]:
    """Both kinds of evidence against motion alone, run by run, on the same traffic."""
    judged = [r for r in tracks if r["group"] == RANDOM and int(r["age_s"]) == JUDGED_AT_S]
    by_run: dict[Evidence, dict[str, list[Row]]] = {e: defaultdict(list) for e in NAMES}
    for row in judged:
        by_run[Evidence(row["evidence"])][row["seed"]].append(row)
    seeds = sorted(by_run[Evidence.BOTH])
    rng = np.random.default_rng(1)
    picks = [seeds, *(rng.choice(seeds, len(seeds)).tolist() for _ in range(1000))]
    rows: list[list[object]] = []
    for name, measure in (
        ("balanced accuracy", balanced),
        ("drones called drones", drones_called_drones),
        ("birds called drones", birds_called_drones),
    ):
        values = {
            e: np.array([measure([r for s in pick for r in by_run[e][s]]) for pick in picks])
            for e in (Evidence.MOTION, Evidence.BOTH)
        }
        change = values[Evidence.BOTH] - values[Evidence.MOTION]
        low, high = np.nanpercentile(change[1:], [2.5, 97.5])
        cells = (values[Evidence.MOTION][0], values[Evidence.BOTH][0], change[0], low, high)
        rows.append([name, *(f"{v:.3f}" for v in cells)])
    return rows


def summarise(tracks: list[Row], dwells: list[Row]) -> None:
    rows: list[list[object]] = []
    for evidence in NAMES:
        chosen = [r for r in tracks if r["group"] == RANDOM and r["evidence"] == evidence]
        for age in AGES_S:
            some = [r for r in chosen if int(r["age_s"]) == age]
            count = sum(r["true_class"] in (DRONE, BIRD) for r in some)
            rows.append(["any range", evidence, age, count, *with_interval(some)])
        for low, high in pairwise(BANDS_M):
            some = [
                r
                for r in chosen
                if int(r["age_s"]) == JUDGED_AT_S and low <= int(r["range_m"]) < high
            ]
            count = sum(r["true_class"] in (DRONE, BIRD) for r in some)
            rows.append([f"{low}-{high} m", evidence, JUDGED_AT_S, count, *with_interval(some)])
    write_table(
        OUT / "both-against-motion.csv",
        ["measure", "motion", "both", "change", "ci_low", "ci_high"],
        compare(tracks),
    )
    formatted = [[*r[:4], *(f"{float(str(v)):.3f}" for v in r[4:])] for r in rows]
    write_table(
        OUT / "accuracy.csv",
        ["range", "evidence", "age_s", "tracks", "balanced_accuracy", "ci_low", "ci_high"],
        formatted,
    )

    rows = []
    for group in SHIPPED:
        for evidence in NAMES:
            some = [
                r
                for r in tracks
                if r["group"] == group
                and r["evidence"] == evidence
                and int(r["age_s"]) == JUDGED_AT_S
            ]
            for kind in (DRONE, BIRD):
                real = [r for r in some if r["true_class"] == kind]
                if real:
                    share = np.mean([called(r) == kind for r in real])
                    wrong = np.mean([called(r) == (BIRD if kind == DRONE else DRONE) for r in real])
                    rows.append([group, evidence, kind, len(real), f"{share:.3f}", f"{wrong:.3f}"])
    write_table(
        OUT / "shipped-scenarios.csv",
        ["scenario", "evidence", "true_class", "tracks", "correct", "called_the_other"],
        rows,
    )

    rows = []
    for low, high in pairwise(BANDS_M):
        some = [r for r in dwells if low <= int(r["range_m"]) < high]
        cells = []
        for model in ("features", "network"):
            shares = [
                np.mean([int(r[model]) for r in some if r["true_class"] == c]) for c in CLASSES
            ]
            cells.append(f"{np.mean(shares):.3f}")
        rows.append([f"{low}-{high} m", len(some), *cells])
    write_table(OUT / "dwell-accuracy.csv", ["range", "dwells", "features", "network"], rows)

    rows = []
    near = [r for r in dwells if int(r["range_m"]) < 1000]
    for kind in CLASSES:
        some = [r for r in near if r["true_class"] == kind]
        moving = np.mean([int(r["network"]) for r in some])
        still = np.mean([r["if_still"] == kind for r in some])
        rows.append([kind, len(some), f"{moving:.3f}", f"{still:.3f}"])
    write_table(
        OUT / "frozen-rotors.csv", ["true_class", "dwells", "correct", "correct_if_still"], rows
    )

    rows = []
    for evidence in NAMES:
        for start, end, count, stated, right in reliability(tracks, evidence):
            rows.append(
                [evidence, f"{start:.1f}-{end:.1f}", count, f"{stated:.3f}", f"{right:.3f}"]
            )
        rows.append(
            [evidence, "expected calibration error", "", "", f"{error(tracks, evidence):.3f}"]
        )
    write_table(
        OUT / "calibration.csv",
        ["evidence", "stated_drone", "tracks", "mean_stated", "actual"],
        rows,
    )


def reliability(
    tracks: list[Row], evidence: Evidence
) -> list[tuple[float, float, int, float, float]]:
    """Stated probability of "drone" against how often it was one, classes weighted equally."""
    some = [
        r
        for r in tracks
        if r["group"] == RANDOM and r["evidence"] == evidence and int(r["age_s"]) == JUDGED_AT_S
    ]
    size: dict[str, int] = defaultdict(int)
    for r in some:
        size[r["true_class"]] += 1
    stated = np.array([float(r[f"p_{DRONE}"]) for r in some])
    real = np.array([r["true_class"] == DRONE for r in some])
    weight = np.array([1 / size[r["true_class"]] for r in some])
    found = []
    for low in np.arange(0, 1, 0.1).tolist():
        inside = (stated >= low) & (stated < low + 0.1 + 1e-9 * (low > 0.85))
        if inside.sum() >= 10:
            w = weight[inside]
            found.append(
                (
                    low,
                    low + 0.1,
                    int(inside.sum()),
                    float(np.average(stated[inside], weights=w)),
                    float(np.average(real[inside], weights=w)),
                )
            )
    return found


def error(tracks: list[Row], evidence: Evidence) -> float:
    bins = reliability(tracks, evidence)
    total = sum(count for _, _, count, _, _ in bins)
    return sum(count * abs(stated - real) for _, _, count, stated, real in bins) / total


def plot_accuracy() -> None:
    rows = read_table(OUT / "accuracy.csv")
    figure, axes = plt.subplots(figsize=(7.6, 4.3))
    centres = [(a + b) / 2000 for a, b in pairwise(BANDS_M)]
    for evidence, name in NAMES.items():
        some = [r for r in rows if r["evidence"] == evidence and r["range"] != "any range"]
        value = [100 * float(r["balanced_accuracy"]) for r in some]
        low = [100 * float(r["ci_low"]) for r in some]
        high = [100 * float(r["ci_high"]) for r in some]
        colour = COLOURS[evidence]
        axes.fill_between(centres, low, high, color=colour, alpha=0.12, linewidth=0)
        axes.plot(
            centres,
            value,
            color=colour,
            linewidth=2,
            marker="o",
            markersize=7,
            markeredgecolor="white",
            label=name,
        )
    axes.axhline(50, color=MUTED, linewidth=1, linestyle=(0, (4, 4)))
    axes.annotate(
        "guessing", (4.0, 50), (0, 4), textcoords="offset points", color=MUTED, ha="right"
    )
    style(axes, "Range from the radar (km)", "Balanced accuracy, drone or bird (%)")
    axes.set_ylim(0, 102)
    axes.legend(frameon=False, labelcolor=INK, loc="lower left")
    save(figure, OUT / "accuracy-vs-range.png")


def plot_calibration(tracks: list[Row]) -> None:
    figure, axes = plt.subplots(figsize=(4.8, 4.6))
    bins = reliability(tracks, Evidence.BOTH)
    axes.plot([0, 100], [0, 100], color=MUTED, linewidth=1, linestyle=(0, (4, 4)))
    axes.plot(
        [100 * b[3] for b in bins],
        [100 * b[4] for b in bins],
        color=BLUE,
        linewidth=2,
        marker="o",
        markersize=8,
        markeredgecolor="white",
    )
    axes.annotate("perfectly honest", (70, 70), (6, -14), textcoords="offset points", color=MUTED)
    style(axes, "Stated chance of being a drone (%)", "How often it was one (%)")
    axes.set_xlim(0, 100)
    axes.set_ylim(0, 102)
    axes.set_aspect("equal")
    save(figure, OUT / "calibration.png")


def main() -> None:
    parser = argparse.ArgumentParser(description="Phase 5: telling drones from birds")
    parser.add_argument("--figures", action="store_true", help="redraw from saved tables only")
    OUT.mkdir(parents=True, exist_ok=True)
    if not parser.parse_args().figures:
        simulate()
    tracks, dwells = read_table(OUT / "tracks.csv"), read_table(OUT / "dwells.csv")
    summarise(tracks, dwells)
    plot_accuracy()
    plot_calibration(tracks)


if __name__ == "__main__":
    main()
