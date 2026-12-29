import csv
from pathlib import Path

import pytest

from cuas.batch import change, load_experiment, paired, plan, run_experiment
from cuas.cli import main
from cuas.scenario import ScenarioError

SCENARIOS = Path(__file__).parent.parent / "scenarios"
SMALL = """
name: small
seeds: {first: 5, count: 2}
scenarios: [s1-single-inbound]
configurations:
  all: {}
  radar: {fusion: {sensors: [radar-1]}, evidence: none}
variations:
  short: {duration_s: 4}
  noisy: {duration_s: 4, sensors: {radar-1: {radar: {noise_figure_db: 9}}}}
"""


@pytest.fixture
def small(tmp_path: Path) -> Path:
    path = tmp_path / "small.yaml"
    path.write_text(SMALL)
    return path


def test_changes_touch_only_what_they_name() -> None:
    data = {"a": 1, "things": [{"id": "x", "size": 1}, {"id": "y", "size": 2}]}
    assert change(data, {"things": {"x": {"size": 5}}}) == {
        "a": 1,
        "things": [{"id": "x", "size": 5}, {"id": "y", "size": 2}],
    }
    changed = change(data, {"things": {"*": {"size": 0}, "y": None, "z": {"size": 9}}})
    assert changed["things"] == [{"id": "x", "size": 0}, {"id": "z", "size": 9}]
    assert data["things"][1] == {"id": "y", "size": 2}  # type: ignore[index]
    with pytest.raises(ScenarioError, match="no such item"):
        change(data, {"things": {"w": None}})


@pytest.mark.req("SRS-EXP-02")
def test_every_configuration_meets_the_same_seeds(small: Path) -> None:
    jobs = plan(load_experiment(small), SCENARIOS)
    assert len(jobs) == 2 * 2 * 2
    seeds: dict[str, list[int]] = {}
    for job in jobs:
        seeds.setdefault(job.configuration, []).append(job.scenario.seed)
    assert seeds["all"] == seeds["radar"] == [5, 6, 5, 6]
    radar = jobs[-1].scenario.sensors[0].radar
    assert radar is not None and radar.noise_figure_db == 9


@pytest.mark.req("SRS-EXP-02")
def test_differences_are_taken_run_by_run() -> None:
    rows = [
        {"scenario": "s", "variation": "v", "configuration": c, "seed": seed, "error": error}
        for c, values in (("new", [1.0, 5.0, None]), ("old", [2.0, 9.0, 4.0]))
        for seed, error in enumerate(values)
    ]
    assert paired(rows, "error", {"configuration": "new"}, {"configuration": "old"}) == [-1, -4]


@pytest.mark.req("SRS-EXP-01")
def test_a_batch_is_repeatable_and_leaves_tables(small: Path, tmp_path: Path) -> None:
    rows = run_experiment(small, SCENARIOS, tmp_path / "a")
    again = run_experiment(small, SCENARIOS, tmp_path / "b", runs=1)
    assert again == [row for row in rows if row["seed"] == 5]
    with (tmp_path / "a/runs.csv").open() as file:
        assert len(list(csv.DictReader(file))) == 8
    assert (tmp_path / "a/summary.csv").exists() and (tmp_path / "a/differences.csv").exists()


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ("sensors: [radar-1]}", "sensor: [radar-1]}", "unknown fusion setting"),
        ("evidence: none", "evidence: guess", "evidence"),
        ("noise_figure_db: 9", "noise: 9", "noise"),
        ("s1-single-inbound", "s99", "s99"),
    ],
)
def test_mistakes_are_found_before_anything_runs(
    small: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    old: str,
    new: str,
    message: str,
) -> None:
    small.write_text(SMALL.replace(old, new))
    out = tmp_path / "out"
    arguments = ["experiment", str(small), "--scenarios", str(SCENARIOS), "--out", str(out)]
    assert main(arguments) == 1
    assert message in capsys.readouterr().err
    assert not out.exists()


@pytest.mark.req("SRS-EXP-01")
@pytest.mark.parametrize(
    "path", sorted((SCENARIOS.parent / "experiments").glob("*.yaml")), ids=lambda p: p.stem
)
def test_shipped_experiments_are_valid(path: Path) -> None:
    experiment = load_experiment(path)
    one = experiment.seeds.model_copy(update={"count": 1})
    assert plan(experiment.model_copy(update={"seeds": one}), SCENARIOS)
