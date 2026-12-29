"""Runs a whole experiment, described in one file, on all processor cores.

An experiment compares *configurations* of the system over *scenarios*, several
*variations* of each, and many seeds. Every configuration meets the same seeds, so
differences between them are taken run by run (SRS-EXP-01, SRS-EXP-02).

    name: e2-fusion
    seeds: {first: 70000, count: 30}
    scenarios: [s1-single-inbound, s4-stop-and-hover]
    configurations:            # the first is the one the others are compared with
      all: {}
      radar: {fusion: {sensors: [radar-1]}}
    variations:                # optional; the first is the reference
      clear: {}
      rain: {weather: {rain_mm_h: 25}}

A variation changes only what it names. Items with an id, such as sensors, are named by
it; ``"*"`` means every item, and ``null`` removes one.
"""

import csv
import math
import tempfile
from collections import defaultdict
from collections.abc import Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any, Self

from pydantic import Field, TypeAdapter, ValidationError, model_validator

from cuas.detect.classifier import Evidence
from cuas.detect.fusion import FusionSettings
from cuas.evaluate.report import score
from cuas.evaluate.statistics import Estimate, bootstrap_mean, sign_flip_p
from cuas.runner import EVENTS_FILE, run
from cuas.scenario import Config, Scenario, ScenarioError, load_scenario, read_yaml, validate

NOT_MEASURED = ("scenario", "seed", "gospa_cutoff_m")


class Seeds(Config):
    first: Annotated[int, Field(ge=0)]
    count: Annotated[int, Field(ge=1)]


class Configuration(Config):
    fusion: Annotated[dict[str, Any], Field(default_factory=dict)]
    evidence: Evidence = Evidence.ALL

    @property
    def settings(self) -> FusionSettings:
        return TypeAdapter(FusionSettings).validate_python(self.fusion)

    @model_validator(mode="after")
    def _check(self) -> Self:
        unknown = set(self.fusion) - set(FusionSettings.__dataclass_fields__)
        if unknown:
            raise ValueError(f"unknown fusion setting {', '.join(sorted(unknown))}")
        _ = self.settings
        return self


class Experiment(Config):
    name: str
    question: str = ""
    seeds: Seeds
    scenarios: Annotated[tuple[str, ...], Field(min_length=1)]
    configurations: Annotated[dict[str, Configuration], Field(min_length=1)]
    variations: Annotated[
        dict[str, dict[str, Any]],
        Field(min_length=1, default_factory=lambda: {"as written": {}}),
    ]


Row = dict[str, Any]


@dataclass(frozen=True)
class Job:
    scenario: Scenario
    name: str
    variation: str
    configuration: str
    settings: Configuration


def change(data: Any, changes: Any) -> Any:
    """Apply changes to part of a scenario, leaving everything else as it was."""
    if not isinstance(changes, Mapping):
        return changes
    if isinstance(data, list):
        items = {item["id"]: item for item in data}
        for name in [*items] if "*" in changes else []:
            items[name] = change(items[name], changes["*"])
        for name, new in changes.items():
            if name == "*":
                continue
            if new is None:
                if name not in items:
                    raise ScenarioError(f"cannot remove '{name}': there is no such item")
                del items[name]
            else:
                items[name] = change(items.get(name, {"id": name}), new)
        return list(items.values())
    merged = dict(data) if isinstance(data, Mapping) else {}
    for name, new in changes.items():
        merged[name] = change(merged.get(name), new)
    return merged


def load_experiment(path: Path) -> Experiment:
    try:
        return Experiment.model_validate(read_yaml(path))
    except ValidationError as error:
        raise ScenarioError(f"{path}: invalid experiment: {error}") from error


def plan(experiment: Experiment, scenario_folder: Path) -> list[Job]:
    """Every run needed. All scenarios are checked before the first one starts."""
    jobs = []
    for name in experiment.scenarios:
        original = load_scenario(scenario_folder / f"{name}.yaml").model_dump(mode="json")
        for label, changes in experiment.variations.items():
            varied = change(original, changes)
            for seed in range(
                experiment.seeds.first, experiment.seeds.first + experiment.seeds.count
            ):
                scenario = validate(varied | {"seed": seed}, f"{name}, {label}")
                jobs += [
                    Job(scenario, name, label, key, value)
                    for key, value in experiment.configurations.items()
                ]
    return jobs


def carry_out(job: Job) -> Row:
    with tempfile.TemporaryDirectory() as folder:
        result = run(job.scenario, Path(folder), job.settings.settings, job.settings.evidence)
        report = score(Path(folder) / EVENTS_FILE).as_dict()
    return {
        "scenario": job.name,
        "variation": job.variation,
        "configuration": job.configuration,
        "seed": job.scenario.seed,
        **{key: value for key, value in report.items() if key not in NOT_MEASURED},
        "sha256": result.sha256,
    }


def paired(
    rows: Sequence[Row], measure: str, first: Mapping[str, str], second: Mapping[str, str]
) -> list[float]:
    """Differences, first minus second, over runs that share a seed and all else.

    Pairs in which either value does not exist are left out, so check their number.
    """
    chosen: list[dict[tuple[Any, ...], float]] = []
    for wanted in (first, second):
        rest = [k for k in ("scenario", "variation", "configuration", "seed") if k not in wanted]
        chosen.append(
            {
                tuple(row[k] for k in rest): float(row[measure])
                for row in rows
                if all(row[k] == v for k, v in wanted.items()) and row[measure] not in (None, "")
            }
        )
    a, b = chosen
    return [a[key] - b[key] for key in a if key in b]


def _cells(estimate: Estimate) -> list[object]:
    return [f"{estimate.value:.4g}", f"{estimate.low:.4g}", f"{estimate.high:.4g}"]


def _write(path: Path, header: Sequence[str], rows: Sequence[Sequence[object]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)


def summarise(experiment: Experiment, rows: Sequence[Row], out: Path) -> None:
    """Write ``runs.csv``, ``summary.csv`` and ``differences.csv``."""
    header = list(rows[0])
    _write(out / "runs.csv", header, [[row[key] for key in header] for row in rows])
    measures = header[4:-1]

    groups: dict[tuple[str, str, str], list[Row]] = defaultdict(list)
    for row in rows:
        groups[row["scenario"], row["variation"], row["configuration"]].append(row)
    table: list[list[object]] = []
    for names, group in groups.items():
        for measure in measures:
            known = [float(row[measure]) for row in group if row[measure] is not None]
            if known:
                table.append([*names, measure, len(known), *_cells(bootstrap_mean(known))])
    _write(
        out / "summary.csv",
        ["scenario", "variation", "configuration", "measure", "runs", "mean", "low", "high"],
        table,
    )

    baseline = next(iter(experiment.configurations))
    reference = next(iter(experiment.variations))
    table = []
    for scenario, variation, configuration in groups:
        here = {"scenario": scenario, "variation": variation, "configuration": configuration}
        for against in (here | {"configuration": baseline}, here | {"variation": reference}):
            if against == here:
                continue
            for measure in measures:
                values = paired(rows, measure, here, against)
                if values and not all(math.isclose(v, 0.0) for v in values):
                    other = [against["variation"], against["configuration"], measure, len(values)]
                    p = f"{sign_flip_p(values):.4f}"
                    table.append([*here.values(), *other, *_cells(bootstrap_mean(values)), p])
    _write(
        out / "differences.csv",
        [
            "scenario",
            "variation",
            "configuration",
            "minus_variation",
            "minus_configuration",
            "measure",
            "pairs",
            "difference",
            "low",
            "high",
            "p",
        ],
        table,
    )


def run_experiment(
    path: Path, scenario_folder: Path, out: Path, runs: int | None = None
) -> list[Row]:
    """Carry out the experiment. ``runs`` replaces the number of seeds, for a quick trial."""
    experiment = load_experiment(path)
    if runs is not None:
        seeds = Seeds(first=experiment.seeds.first, count=runs)
        experiment = experiment.model_copy(update={"seeds": seeds})
    jobs = plan(experiment, scenario_folder)
    out.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor() as pool:
        rows = list(pool.map(carry_out, jobs, chunksize=1))
    summarise(experiment, rows, out)
    return rows
