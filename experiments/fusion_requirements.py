"""Phase 4 check: does the fusion tracker still meet the detection requirements?

    uv run python experiments/fusion_requirements.py    # about 20 minutes on 4 cores

Repeats the range and false-track checks of Phase 2 with all four sensors in use, and
checks accuracy and how honest the stated uncertainty is. Writes one table in
docs/results/phase-4.
"""

import math
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from common import ROOT, write_table
from radar_validation import S1, poisson_interval, wilson, with_target

from cuas.contracts import Track
from cuas.detect.classifier import Evidence
from cuas.detect.fusion import FusionSettings
from cuas.evaluate.report import score
from cuas.eventlog import read_events
from cuas.runner import EVENTS_FILE, run

OUT = ROOT / "docs/results/phase-4"
RUNS = 385
FIRST_SEED = 3000
FALSE_TRACK_HOURS = 20
SPEEDS = {20: 3000.0, 40: 2700.0}


def approach(job: tuple[int, int]) -> tuple[float, float, float, float]:
    """Confirmation range, RMSE at 1-2 km, and mean and 95%-coverage of position NEES there."""
    speed, seed = job
    scenario = with_target(speed, 5000.0, 0.0, round(3000 / speed))
    with tempfile.TemporaryDirectory() as folder:
        run(
            scenario.model_copy(update={"seed": seed}),
            Path(folder),
            FusionSettings(),
            Evidence.NONE,
        )
        path = Path(folder) / EVENTS_FILE
        result = score(path)
        nees = []
        for event in read_events(path):
            if event["type"] != "track":
                continue
            track = Track.model_validate(event)
            truth = np.array([0.0, 5000.0 - speed * track.time, 100.0])
            error = np.array(track.state[:3]) - truth
            if 1000 <= truth[1] <= 2000 and np.linalg.norm(error) < 100:
                covariance = np.array(track.covariance)[:3, :3]
                nees.append(float(error @ np.linalg.solve(covariance, error)))
    inside = float(np.mean(np.array(nees) <= 7.815)) if nees else math.nan
    return (
        result.first_confirmed_range_m or 0.0,
        result.horizontal_rmse_1_to_2_km_m or math.nan,
        float(np.mean(nees)) if nees else math.nan,
        inside,
    )


def false_tracks(seed: int) -> int:
    scenario = S1.model_copy(update={"targets": (), "duration_s": 3600.0, "seed": seed})
    with tempfile.TemporaryDirectory() as folder:
        run(scenario, Path(folder), FusionSettings(), Evidence.NONE)
        return score(Path(folder) / EVENTS_FILE).false_tracks


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    rows: list[list[object]] = []
    with ProcessPoolExecutor() as pool:
        for speed, required in SPEEDS.items():
            jobs = [(speed, seed) for seed in range(FIRST_SEED, FIRST_SEED + RUNS)]
            results = np.array(list(pool.map(approach, jobs, chunksize=8)))
            met = int(np.sum(results[:, 0] >= required))
            low, high = wilson(met, RUNS)
            name = f"confirmed by {required:g} m at {speed} m/s"
            rows.append([name, f"{met / RUNS:.3f}", f"{low:.3f}", f"{high:.3f}"])
            for column, label in (
                (1, "horizontal RMSE at 1-2 km (m)"),
                (2, "mean position NEES at 1-2 km (ideal 3)"),
                (3, "share of errors inside the stated 95% region"),
            ):
                values = results[:, column][~np.isnan(results[:, column])]
                half = 1.96 * float(np.std(values, ddof=1)) / math.sqrt(len(values))
                mean = float(np.mean(values))
                cells = [f"{v:.3f}" for v in (mean, mean - half, mean + half)]
                rows.append([f"{label} at {speed} m/s", *cells])
        seeds = range(FIRST_SEED, FIRST_SEED + FALSE_TRACK_HOURS)
        count = sum(pool.map(false_tracks, seeds))
    low, high = poisson_interval(count, FALSE_TRACK_HOURS)
    rate = f"{count / FALSE_TRACK_HOURS:.2f}"
    rows.append(["false tracks per hour of empty sky", rate, f"{low:.2f}", f"{high:.2f}"])
    write_table(OUT / "requirements.csv", ["measure", "value", "ci_low", "ci_high"], rows)
    sys.stdout.write((OUT / "requirements.csv").read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
