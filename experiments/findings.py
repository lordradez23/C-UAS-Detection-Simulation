"""Tests the three hypotheses and draws the Phase 7 figures from the recorded tables.

    uv run python experiments/findings.py [FOLDER]    # a few seconds

The tests were fixed before the evaluation runs were looked at. One per hypothesis:

H1  Mean GOSPA error, all sensors minus radar only. Each seed's error is averaged over
    all eight scenarios, so a seed is one observation.
H2  Track continuity in S7 with every drone silent, estimated minus means absent.
H3  False alerts per hour with birds only, both kinds of evidence minus motion only.

The p-values are adjusted together by Holm's method. All else is exploratory.
"""

import sys
from collections import defaultdict
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from common import AQUA, BLUE, INK, MUTED, ORANGE, ROOT, read_table, save, style, write_table
from matplotlib.axes import Axes

from cuas.batch import paired
from cuas.evaluate.statistics import bootstrap_mean, holm, sign_flip_p

Table = list[dict[str, str]]
SCENARIO_NAMES = {
    "s1-single-inbound": "Single inbound",
    "s2-fast-low": "Fast and low",
    "s3-radio-silent": "Falls silent",
    "s4-stop-and-hover": "Stops and hovers",
    "s5-birds-only": "Birds only",
    "s6-through-a-flock": "Through a flock",
    "s7-five-drones": "Five drones",
    "s8-authorised-and-false": "Approved and false",
}


def by_seed(rows: Table, configuration: str, measure: str) -> dict[str, float]:
    values = defaultdict(list)
    for row in rows:
        if row["configuration"] == configuration:
            values[row["seed"]].append(float(row[measure]))
    return {seed: float(np.mean(found)) for seed, found in values.items()}


def hypotheses(folder: Path) -> None:
    fusion = read_table(folder / "e2-fusion/runs.csv")
    all_four = by_seed(fusion, "all sensors", "mean_gospa_m")
    radar = by_seed(fusion, "radar only", "mean_gospa_m")
    h1 = [all_four[seed] - radar[seed] for seed in all_four]

    silent = {"variation": "100% silent"}
    h2 = paired(
        read_table(folder / "e3-radio-silence/runs.csv"),
        "drone_continuity",
        silent | {"configuration": "estimated"},
        silent | {"configuration": "means absent"},
    )
    h3 = next(
        row
        for row in read_table(folder / "e4-micro-doppler/differences.csv")
        if row["minus"] == "motion only"
    )
    adjusted = holm({"H1": sign_flip_p(h1), "H2": sign_flip_p(h2), "H3": float(h3["p"])})
    rows: list[list[object]] = []
    for name, measure, values in (
        ("H1", "mean GOSPA, all sensors minus radar only (m)", h1),
        ("H2", "continuity of silent drones, estimated minus means absent", h2),
    ):
        found = bootstrap_mean(values)
        cells = [f"{x:.4g}" for x in (found.value, found.low, found.high)]
        rows.append([name, measure, found.n, *cells, f"{adjusted[name]:.4f}"])
    rows.append(
        [
            "H3",
            "false alerts per hour, both minus motion only",
            *(h3[key] for key in ("pairs", "false_alerts_per_hour", "low", "high")),
            f"{adjusted['H3']:.4f}",
        ]
    )
    header = ["hypothesis", "measure", "pairs", "difference", "low", "high", "p_adjusted"]
    write_table(folder / "hypotheses.csv", header, rows)
    for row in rows:
        print(*row, sep=" | ")


def forest(
    axes: Axes, rows: Table, labels: list[tuple[str, str]], colour: str, shift: float
) -> None:
    """One estimate and its 95% interval per line, by position in ``labels``."""
    for at, (_, key) in enumerate(labels):
        row = next((r for r in rows if r["key"] == key), None)
        if row is None:  # no difference in any run
            axes.plot(0, at + shift, "o", color=colour, markersize=6)
            continue
        low, high = float(row["low"]), float(row["high"])
        axes.plot([low, high], [at + shift] * 2, color=colour, linewidth=2)
        axes.plot(float(row["difference"]), at + shift, "o", color=colour, markersize=6)


def finish(axes: Axes, labels: list[tuple[str, str]], xlabel: str) -> None:
    style(axes, xlabel, "")
    axes.axvline(0, color=INK, linewidth=1)
    axes.set_yticks(range(len(labels)), [label for label, _ in labels], color=INK)
    axes.invert_yaxis()
    axes.grid(axis="y", visible=False)


def draw_fusion(folder: Path) -> None:
    rows = [
        row | {"key": row["scenario"]}
        for row in read_table(folder / "e2-fusion/differences.csv")
        if row["measure"] == "mean_gospa_m"
    ]
    labels = [(name, key) for key, name in SCENARIO_NAMES.items()]
    configurations = ["radar only", "without RF", "without sound", "without camera"]
    figure, panels = plt.subplots(1, 4, figsize=(11, 3.6), sharey=True, sharex=True)
    for axes, name in zip(panels, configurations, strict=True):
        forest(axes, [r for r in rows if r["configuration"] == name], labels, BLUE, 0)
        finish(axes, labels, "Extra error (m)")
        axes.set_title(name[0].upper() + name[1:], loc="left", color=INK, fontsize=11)
    panels[0].invert_yaxis()
    panels[0].set_ylim(len(labels) - 0.5, -0.5)
    save(figure, folder / "fusion.png")


def draw_silence(folder: Path) -> None:
    rows = [
        row
        for row in read_table(folder / "e3-radio-silence/summary.csv")
        if row["measure"] == "drone_continuity"
    ]
    figure, axes = plt.subplots(figsize=(6.4, 3.6))
    series = [
        ("means absent", "Silence means absent", ORANGE, "s"),
        ("ignored", "Silence ignored", AQUA, "D"),
        ("estimated", "Estimated (this project)", BLUE, "o"),
    ]
    shares = [("0% silent", 0), ("40% silent", 1), ("100% silent", 2)]
    for shift, (key, label, colour, marker) in zip((-0.12, 0, 0.12), series, strict=True):
        for name, x in shares:
            row = next(r for r in rows if r["configuration"] == key and r["variation"] == name)
            mean, low, high = (100 * float(row[k]) for k in ("mean", "low", "high"))
            axes.plot([x + shift] * 2, [low, high], color=colour, linewidth=2)
            axes.plot(x + shift, mean, marker, color=colour, label=label if x == 0 else None)
    style(axes, "Drones that never transmit", "Time tracked after confirmation (%)")
    axes.set_xticks([0, 1, 2], ["None of 5", "2 of 5", "All 5"])
    axes.set_xlim(-0.4, 2.4)
    axes.grid(axis="x", visible=False)
    axes.legend(frameon=False, labelcolor=INK, loc="best")
    save(figure, folder / "radio-silence.png")


def draw_changes(folder: Path, experiment: str, file: str) -> None:
    """Change caused by each variation, against the first one."""
    rows = [
        row | {"key": row["variation"]}
        for row in read_table(folder / experiment / "differences.csv")
        if row["measure"] == "mean_gospa_m"
    ]
    summary = read_table(folder / experiment / "summary.csv")
    names = list(dict.fromkeys(row["variation"] for row in summary))[1:]
    scenarios = list(dict.fromkeys(row["scenario"] for row in summary))
    labels = [(name[0].upper() + name[1:], name) for name in names]
    figure, panels = plt.subplots(
        1,
        len(scenarios),
        figsize=(3.6 * len(scenarios) + 1, 0.42 * len(names) + 1),
        sharey=True,
        sharex=True,
    )
    for axes, scenario in zip(panels, scenarios, strict=True):
        forest(axes, [r for r in rows if r["scenario"] == scenario], labels, BLUE, 0)
        finish(axes, labels, "Extra error (m)")
        axes.set_title(SCENARIO_NAMES[scenario], loc="left", color=INK, fontsize=11)
    panels[0].set_ylim(len(labels) - 0.5, -0.5)
    save(figure, folder / file)


def draw_evidence(folder: Path) -> None:
    rows = read_table(folder / "e4-micro-doppler/results.csv")
    figure, axes = plt.subplots(figsize=(6.4, 2.2))
    for at, row in enumerate(rows):
        low, high = (
            float(row["false_alerts_per_hour_low"]),
            float(row["false_alerts_per_hour_high"]),
        )
        value = float(row["false_alerts_per_hour"])
        axes.plot([low, high], [at, at], color=BLUE, linewidth=2)
        axes.plot(value, at, "o", color=BLUE)
        axes.annotate(f"{value:.2g}", (value, at), (0, 7), textcoords="offset points", ha="center")
    style(axes, "False alerts per hour, 44 birds and no drone", "")
    axes.set_yticks(range(len(rows)), [r["evidence"].capitalize() for r in rows], color=INK)
    axes.set_ylim(len(rows) - 0.5, -0.6)
    axes.set_xlim(left=0)
    axes.axvline(1, color=MUTED, linewidth=1, linestyle="--")
    axes.annotate("Limit", (1, -0.55), (4, 0), textcoords="offset points", color=MUTED, va="top")
    axes.grid(axis="y", visible=False)
    save(figure, folder / "micro-doppler.png")


def main() -> None:
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "docs/results/phase-7"
    draw_fusion(folder)
    draw_silence(folder)
    draw_changes(folder, "e5-degradation", "degradation.png")
    draw_changes(folder, "e6-wrong-assumptions", "wrong-assumptions.png")
    draw_evidence(folder)
    hypotheses(folder)


if __name__ == "__main__":
    main()
