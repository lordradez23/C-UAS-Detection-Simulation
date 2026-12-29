from pathlib import Path
from typing import Any

import pytest
import yaml

from cuas.scenario import Scenario, ScenarioError, load_scenario, parse_scenario

HILL_ON_ROUTE = {"centre": [0, 2500], "height_m": 200, "radius_m": 100}
LOW_FLOCK = {
    "id": "f",
    "count": 1,
    "style": "soaring",
    "centre": [0, 0, 30],
    "radius_m": 50,
    "speed_mps": 10,
}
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
        (("sensors", 0, "rf"), {}, "sensors.0: rf settings do not apply"),
        (("faults",), [{"sensor": "x", "failed": True}], "faults: no sensor is called 'x'"),
        (("faults",), [{"sensor": "rf-1"}], "faults.0: a fault needs at least one effect"),
        (
            ("faults",),
            [{"sensor": "rf-1", "failed": True, "start_s": 5, "end_s": 5}],
            "faults.0: end_s must be after start_s",
        ),
        (("targets", 0, "emission_switches_s"), [9, 3], "emission_switches_s must increase"),
        (("terrain", "hills"), [HILL_ON_ROUTE], "target 'intruder-1' flies through a hill"),
        (("flocks",), [LOW_FLOCK], "flocks.0: centre must be higher"),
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


def test_sensor_inside_a_building_is_rejected(reference: Scenario) -> None:
    x, y, z = reference.sensors[0].position
    building = {"centre": [x, y], "size": [20, 20], "height_m": z + 5}
    data = reference.model_dump(mode="json") | {"terrain": {"buildings": [building]}}
    with pytest.raises(ScenarioError, match="sensor 'radar-1' is inside a hill or building"):
        parse_scenario(yaml.safe_dump(data))


def test_every_sensor_gets_default_settings_for_its_kind(reference: Scenario) -> None:
    for sensor in reference.sensors:
        given = [sensor.radar, sensor.rf, sensor.acoustic, sensor.camera, sensor.remote_id]
        assert sum(settings is not None for settings in given) == 1


@pytest.mark.req("SRS-SCN-01")
def test_scenario_can_extend_another_file(tmp_path: Path) -> None:
    base = SCENARIOS[0].parent / "common/reference-site.yaml"
    (tmp_path / "base.yaml").write_text(base.read_text())
    child = tmp_path / "child.yaml"
    text = "name: child\ndescription: d\nseed: 1\nduration_s: 10\n"
    child.write_text("extends: base.yaml\n" + text)
    assert len(load_scenario(child).sensors) >= 4
    (tmp_path / "base.yaml").write_text("extends: other.yaml")
    with pytest.raises(ScenarioError, match="without 'extends'"):
        load_scenario(child)
