import json
from pathlib import Path

from cuas.console.saved import record, save_all
from cuas.scenario import load_scenario

SCENARIOS = Path(__file__).parent.parent / "scenarios"


def test_a_saved_run_holds_what_the_console_shows() -> None:
    scenario = load_scenario(SCENARIOS / "s7-five-drones.yaml").model_copy(
        update={"duration_s": 30.0}
    )
    saved = record(scenario)
    frames = saved["frames"]
    assert [frame["time"] for frame in frames] == [i / 2 for i in range(61)]
    assert saved["setting"]["live"] is False and "targets" not in saved["setting"]
    assert frames[-1]["tracks"] and frames[-1]["truth"]
    for frame in frames:
        for track in frame["tracks"]:
            assert track["time"] <= frame["time"]


def test_every_scenario_is_listed(tmp_path: Path) -> None:
    text = (SCENARIOS / "s1-single-inbound.yaml").read_text()
    common = SCENARIOS / "common"
    (tmp_path / "common").mkdir()
    for file in common.iterdir():
        (tmp_path / "common" / file.name).write_bytes(file.read_bytes())
    lines = ["duration_s: 2" if x.startswith("duration_s:") else x for x in text.splitlines()]
    (tmp_path / "short.yaml").write_text("\n".join(lines))
    save_all(tmp_path, tmp_path / "out")
    (listed,) = json.loads((tmp_path / "out/index.json").read_text())
    assert listed["name"] == "short" and listed["description"]
    assert len(json.loads((tmp_path / "out/short.json").read_text())["frames"]) == 5
