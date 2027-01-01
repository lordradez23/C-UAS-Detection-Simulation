"""The website's engine, in ordinary Python. The tests in website/ run it in a browser."""

import json
import time as clock
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from cuas.console.browser import BrowserConsole

SCENARIOS = Path(__file__).parent.parent / "scenarios"


@pytest.fixture
def console(tmp_path: Path) -> BrowserConsole:
    return BrowserConsole(str(SCENARIOS), str(tmp_path / "runs"))


def until(console: BrowserConsole, wanted: Callable[[dict[str, Any]], bool]) -> dict[str, Any]:
    end = clock.monotonic() + 30
    while clock.monotonic() < end:
        console.tick()
        frame: dict[str, Any] = json.loads(console.frame() or "{}")
        if wanted(frame):
            return frame
        clock.sleep(0.005)
    raise AssertionError("the expected frame never came")


def test_nothing_is_shown_before_a_start(console: BrowserConsole) -> None:
    console.tick()
    assert console.frame() is None
    assert "nothing is running" in (console.obey('{"do": "play"}') or "")
    offered = json.loads(console.offer())
    assert len(offered["scenarios"]) == 8 and offered["recordings"] == []


def test_it_runs_and_obeys_without_threads_or_a_server(console: BrowserConsole) -> None:
    setting = json.loads(console.start('{"scenario": "s8-authorised-and-false", "seed": 3}'))
    assert setting["type"] == "setting" and setting["live"] is True
    assert console.obey('{"do": "speed", "value": 20}') is None
    assert console.obey('{"do": "fault", "sensor": "rf-1", "failed": true}') is None
    assert console.obey('{"do": "truth", "shown": true}') is None
    frame = until(console, lambda f: bool(f["alerts"]))
    assert frame["truth"]
    assert {s["sensor_id"]: s["health"] for s in frame["sensors"]}["rf-1"] == "failed"
    assert "not understood" in (console.obey('{"do": "fly"}') or "")


def test_a_run_can_be_shown_again(console: BrowserConsole) -> None:
    console.start('{"scenario": "s2-fast-low"}')
    console.obey('{"do": "speed", "value": 20}')
    until(console, lambda f: f["time"] > 5)
    (name,) = console.recordings()
    assert json.loads(console.start(json.dumps({"recording": name})))["live"] is False
    console.obey('{"do": "pause"}')
    console.obey('{"do": "seek", "time": 4}')
    assert json.loads(console.frame() or "")["time"] == 4


@pytest.mark.parametrize("wanted", ['{"scenario": "../secret"}', "{}", '{"seed": -1}', "no"])
def test_a_bad_start_is_explained(console: BrowserConsole, wanted: str) -> None:
    assert "could not start" in json.loads(console.start(wanted))["message"]


def test_a_run_still_going_is_shown_again_in_full(console: BrowserConsole) -> None:
    console.start('{"scenario": "s7-five-drones"}')
    console.obey('{"do": "speed", "value": 20}')
    reached = until(console, lambda f: f["time"] > 20 and len(f["detections"]) > 5)
    (name,) = console.recordings()
    console.start(json.dumps({"recording": name}))
    console.obey('{"do": "pause"}')
    console.obey(json.dumps({"do": "seek", "time": reached["time"] + 0.001}))  # it is rounded
    again = json.loads(console.frame() or "")
    assert again["detections"][-5:] == reached["detections"][-5:]  # the newest are the last


def test_the_newest_run_is_offered_first(console: BrowserConsole) -> None:
    for scenario in ("s7-five-drones", "s2-fast-low", "s3-radio-silent"):
        console.start(json.dumps({"scenario": scenario}))
        assert console.recordings()[0].startswith(f"live/{scenario}")
        console.obey('{"do": "speed", "value": 20}')
        until(console, lambda f: f["time"] > 10)


def test_a_bad_start_leaves_the_present_run_going(console: BrowserConsole) -> None:
    console.start('{"scenario": "s2-fast-low"}')
    console.start('{"recording": "live/none"}')
    assert console.obey('{"do": "weather", "weather": {}}') is None
    until(console, lambda f: f["time"] > 0.5)
