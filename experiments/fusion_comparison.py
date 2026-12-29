"""Phase 4 check: does combining sensors help, and does modelling radio silence matter?

    uv run python experiments/fusion_comparison.py            # about 9 minutes on 4 cores
    uv run python experiments/fusion_comparison.py --figures  # redraw from saved tables

Every tracker sees the same simulated detections for a given seed, except that a camera
points where that tracker sends it. Seeds were not used while developing the tracker.
This is a small preliminary version of experiments E2 and E3, which Phase 7 runs in full.
"""

import argparse
import math
import tempfile
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from common import BLUE, INK, MUTED, ORANGE, ROOT, read_table, save, style, write_table
from scipy.stats import t as student

from cuas.detect.classifier import Evidence
from cuas.detect.fusion import Association, FusionSettings, RfSilence
from cuas.detect.tracker import TrackerSettings
from cuas.evaluate.report import score
from cuas.pipeline import Settings
from cuas.runner import EVENTS_FILE, run
from cuas.scenario import load_scenario

OUT = ROOT / "docs/results/phase-4"
RUNS = OUT / "runs.csv"
SEEDS = range(2000, 2020)

DRONE_SCENARIOS = {
    "s1-single-inbound": "S1: flies straight in",
    "s2-fast-low": "S2: fast, low, behind a ridge",
    "s3-radio-silent": "S3: goes radio-silent",
    "s4-stop-and-hover": "S4: stops and hovers",
}
TRACKERS: dict[str, Settings] = {
    "Phase 2 tracker, radar only": TrackerSettings(),
    "New tracker, radar only": FusionSettings(sensors=("radar-1",)),
    "Radar and RF": FusionSettings(sensors=("radar-1", "rf-1")),
    "Radar and camera": FusionSettings(sensors=("radar-1", "eo-1")),
    "All four sensors": FusionSettings(),
}
ALL, OLD = "All four sensors", "Phase 2 tracker, radar only"
VARIANTS: dict[str, Settings] = {
    "Silence means absent": FusionSettings(rf_silence=RfSilence.ABSENCE),
    "Silence ignored": FusionSettings(rf_silence=RfSilence.IGNORED),
    "Nearest neighbour": FusionSettings(association=Association.NEAREST),
}
MEASURES = ("mean_gospa_m", "drone_continuity", "drone_track_ids", "false_track_samples")

Job = tuple[str, str, int]


def one(job: Job) -> list[object]:
    scenario_name, tracker, seed = job
    scenario = load_scenario(ROOT / f"scenarios/{scenario_name}.yaml")
    with tempfile.TemporaryDirectory() as folder:
        settings = (TRACKERS | VARIANTS)[tracker]
        run(scenario.model_copy(update={"seed": seed}), Path(folder), settings, Evidence.NONE)
        result = score(Path(folder) / EVENTS_FILE).as_dict()
    return [scenario_name, tracker, seed, *(result[m] for m in MEASURES)]


def simulate() -> None:
    jobs = [(s, t, seed) for s in DRONE_SCENARIOS for t in TRACKERS for seed in SEEDS]
    for scenario, variants in (
        ("s3-radio-silent", ("Silence means absent", "Silence ignored")),
        ("s5-birds-only", ("Silence means absent", "Silence ignored", ALL)),
        ("s6-through-a-flock", ("Nearest neighbour", ALL)),
    ):
        # Bird scenarios are slow, so they use fewer seeds.
        seeds = SEEDS if scenario.startswith("s3") else SEEDS[:8]
        jobs += [(scenario, variant, seed) for variant in variants for seed in seeds]
    with ProcessPoolExecutor() as pool:
        write_table(RUNS, ["scenario", "tracker", "seed", *MEASURES], list(pool.map(one, jobs)))


def interval(values: list[float]) -> tuple[float, float, float]:
    """Mean and 95% confidence limits."""
    mean = float(np.mean(values))
    if len(values) < 2:
        return mean, math.nan, math.nan
    half = float(student.ppf(0.975, len(values) - 1) * np.std(values, ddof=1)) / math.sqrt(
        len(values)
    )
    return mean, mean - half, mean + half


Table = dict[tuple[str, str], dict[int, dict[str, float]]]


def load() -> Table:
    table: Table = defaultdict(dict)
    for row in read_table(RUNS):
        table[row["scenario"], row["tracker"]][int(row["seed"])] = {
            m: float(row[m]) if row[m] else math.nan for m in MEASURES
        }
    return table


def summarise(table: Table) -> None:
    rows: list[list[object]] = []
    for (scenario, tracker), runs in table.items():
        row: list[object] = [scenario, tracker, len(runs)]
        for measure in MEASURES:
            mean, low, high = interval([r[measure] for r in runs.values()])
            row += [f"{mean:.3f}", f"{low:.3f}", f"{high:.3f}"]
        rows.append(row)
    columns = [f"{m}{suffix}" for m in MEASURES for suffix in ("", "_low", "_high")]
    write_table(OUT / "summary.csv", ["scenario", "tracker", "runs", *columns], rows)

    pairs = [(s, ALL, other) for s in DRONE_SCENARIOS for other in TRACKERS if other != ALL]
    for scenario, other in (
        ("s3-radio-silent", "Silence means absent"),
        ("s3-radio-silent", "Silence ignored"),
        ("s5-birds-only", "Silence means absent"),
        ("s5-birds-only", "Silence ignored"),
        ("s6-through-a-flock", "Nearest neighbour"),
    ):
        pairs.append((scenario, ALL, other))
    rows = []
    for scenario, first, second in pairs:
        a, b = table[scenario, first], table[scenario, second]
        for measure in MEASURES:
            mean, low, high = interval([a[seed][measure] - b[seed][measure] for seed in a])
            cells = [f"{v:.3f}" for v in (mean, low, high)]
            rows.append([scenario, first, second, measure, len(a), *cells])
    header = ["scenario", "tracker", "minus", "measure", "runs", "difference", "low", "high"]
    write_table(OUT / "paired-differences.csv", header, rows)


def plot(table: Table) -> None:
    figure, panels = plt.subplots(2, 2, figsize=(10, 5.6), sharey=True, sharex=True)
    names = list(TRACKERS)[::-1]
    for axes, (scenario, title) in zip(panels.flat, DRONE_SCENARIOS.items(), strict=True):
        for y, name in enumerate(names):
            values = [r["mean_gospa_m"] for r in table[scenario, name].values()]
            mean, low, high = interval(values)
            colour = {ALL: BLUE, OLD: ORANGE}.get(name, MUTED)
            axes.plot([low, high], [y, y], color=colour, linewidth=2, solid_capstyle="round")
            axes.plot(mean, y, "o", color=colour, markersize=9, markeredgecolor="white")
            axes.annotate(
                f"{mean:.0f} m",
                (mean, y),
                (0, 9),
                textcoords="offset points",
                ha="center",
                color=INK,
                fontsize=9,
            )
        axes.set_yticks(range(len(names)), names)
        axes.set_ylim(-0.6, len(names) - 0.2)
        axes.set_xlim(0, 60)
        style(axes, "", "")
        axes.grid(axis="y", visible=False)
        axes.set_title(title, loc="left", color=INK, fontsize=11)
    for axes in panels[1]:
        axes.set_xlabel("Mean GOSPA error (m), lower is better", color=MUTED)
    figure.tight_layout()
    save(figure, OUT / "fusion-comparison.png")


def main() -> None:
    parser = argparse.ArgumentParser(description="Phase 4: sensor fusion comparison")
    parser.add_argument("--figures", action="store_true", help="redraw from saved runs only")
    if not parser.parse_args().figures:
        OUT.mkdir(parents=True, exist_ok=True)
        simulate()
    table = load()
    summarise(table)
    plot(table)


if __name__ == "__main__":
    main()
