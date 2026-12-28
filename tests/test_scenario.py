from pathlib import Path
from typing import Any

import pytest
import yaml

from cuas.scenario import Scenario, ScenarioError, load_scenario, parse_scenario

SCENARIOS = sorted((Path(__file__).parent.parent / "scenarios").glob("*.yaml"))


@pytest.mark.req("SRS-SCN-01")
@pytest.mark.parametrize("path", SCENARIOS, ids=lambda p: p.stem)
def test_shipped_scenarios_load(path: Path) -> None:
    assert load_scenario(path).name == path.stem


@pytest.mark.req("SRS-SCN-02")
@pytest.mark.parametrize(
    ("path", "value", "expected"),
    [
        (("duration_s",), -5, "duration_s: "),
        (("duration_s",), 180.01, "duration_s must be a multiple of step_s"),
        (("seed",), -1, "seed: "),
        (("typo",), 1, "typo: "),
        (("sensors",), [], "sensors: "),
        (("sensors", 1, "kind"), "sonar", "sensors.1.kind: "),
        (("sensors", 1, "id"), "radar-1", "sensors: duplicate id radar-1"),
        (("sensors", 1, "period_s"), 0.07, "sensor 'rf-1': period_s must be a multiple"),
        (("sensors", 0, "latency_s"), float("nan"), "sensors.0.latency_s: "),
        (("sensors", 0, "radar"), None, "sensors.0: radar settings are required"),
        (("sensors", 0, "radar", "azimuth_beam_deg"), 1, "sensors.0: one search takes 2.70 s"),
        (("sensors", 0, "coverage_m"), 20000, "sensors.0: coverage_m exceeds the unambiguous"),
        (("report_period_s",), 0.07, "report_period_s must be a multiple of step_s"),
        (("targets", 0, "speed_mps"), 90, "targets.0: speed_mps must be 0 to 20"),
        (("targets", 0, "waypoints"), [[0, 0, -1]], "targets.0: waypoints must not be below"),
        (("targets", 0, "waypoints"), [[0, 0, 1], [0, 0, 1]], "targets.0: consecutive"),
        (("site", "zones", 0, "area"), {"shape": "polygon", "vertices": [[0, 0]]}, "vertices: "),
    ],
)
def test_errors_name_the_field(
    reference: Scenario, path: tuple[str | int, ...], value: Any, expected: str
) -> None:
    data = reference.model_dump(mode="json")
    node: Any = data
    for key in path[:-1]:
        node = node[key]
    node[path[-1]] = value
    text = yaml.safe_dump(data)
    with pytest.raises(ScenarioError) as error:
        parse_scenario(text)
    assert expected in str(error.value)


@pytest.mark.req("SRS-SCN-02")
@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("a: [", "not valid YAML"),
        ("seed: 1\nseed: 2", "duplicate key 'seed'"),
        ("", "scenario: "),
    ],
)
def test_malformed_files_are_rejected(text: str, expected: str) -> None:
    with pytest.raises(ScenarioError, match=expected):
        parse_scenario(text)


def test_zone_must_have_height(reference: Scenario) -> None:
    data = reference.model_dump(mode="json")
    data["site"]["zones"][0] |= {"floor_m": 100, "ceiling_m": 50}
    with pytest.raises(ScenarioError, match="ceiling_m must be above floor_m"):
        parse_scenario(yaml.safe_dump(data))


def test_missing_file_is_reported(tmp_path: Path) -> None:
    with pytest.raises(ScenarioError, match="cannot read file"):
        load_scenario(tmp_path / "absent.yaml")
