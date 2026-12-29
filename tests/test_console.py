import asyncio
import json
import time as clock
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from cuas.console.picture import Picture, ellipsoid, setting
from cuas.console.server import _ignore_lost_pages, create_app
from cuas.console.session import Session
from cuas.evaluate.recording import load_recording
from cuas.eventlog import read_events
from cuas.runner import run
from cuas.scenario import load_scenario

SCENARIOS = Path(__file__).parent.parent / "scenarios"


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    app = create_app(SCENARIOS, tmp_path / "runs", ("testserver",))
    with TestClient(app) as found:
        yield found


def until(socket: Any, wanted: Callable[[dict[str, Any]], bool], limit_s: float = 30) -> Any:
    end = clock.monotonic() + limit_s
    while clock.monotonic() < end:
        message = socket.receive_json()
        if wanted(message):
            return message
    raise AssertionError("the expected message never came")


def test_the_setting_gives_nothing_away() -> None:
    scenario = load_scenario(SCENARIOS / "s7-five-drones.yaml").model_dump(mode="json")
    shown = json.dumps(setting(scenario))
    assert "radar-1" in shown and "north-a" not in shown and "targets" not in shown
    assert "seed" not in setting(scenario)


def test_ellipsoid_follows_the_covariance() -> None:
    covariance = np.diag([100.0, 25.0, 4.0, 1, 1, 1])
    found = ellipsoid(covariance.tolist())
    assert found["radii"] == [4, 10, 20]  # two standard deviations
    assert np.linalg.det(np.array(found["axes"])) == pytest.approx(1)


@pytest.mark.req("SRS-UI-01", "SRS-UI-02", "SRS-UI-04")
def test_a_live_run_reaches_the_screen(client: TestClient, tmp_path: Path) -> None:
    started = client.post("/api/session", json={"scenario": "s8-authorised-and-false", "seed": 3})
    assert started.status_code == 200 and started.json()["live"] is True
    with client.websocket_connect("/api/live") as socket:
        assert socket.receive_json()["type"] == "setting"
        first = until(socket, lambda m: m["type"] == "frame")
        assert first["truth"] is None
        socket.send_json({"do": "speed", "value": 20})
        frame = until(socket, lambda m: m["type"] == "frame" and bool(m["alerts"]))
        assert frame["alerts"][0]["reasons"] and frame["truth"] is None
        assert {s["sensor_id"] for s in frame["sensors"]} >= {"radar-1", "rf-1", "eo-1"}
        track = frame["tracks"][0]
        assert len(track["uncertainty"]["radii"]) == 3
        socket.send_json({"do": "truth", "shown": True})
        assert until(socket, lambda m: m.get("truth") is not None)["truth"]
        socket.send_json({"do": "acknowledge", "alert_id": frame["alerts"][0]["alert_id"]})
        until(
            socket,
            lambda m: m["type"] == "frame" and m["alerts"][0]["state"] == "acknowledged",
        )


@pytest.mark.req("SRS-UI-03")
def test_the_examiner_can_break_things(client: TestClient) -> None:
    client.post("/api/session", json={"scenario": "s1-single-inbound"})
    with client.websocket_connect("/api/live") as socket:
        socket.send_json({"do": "speed", "value": 10})
        socket.send_json({"do": "fault", "sensor": "radar-1", "failed": True})
        socket.send_json({"do": "weather", "weather": {"rain_mm_h": 25}})
        socket.send_json({"do": "rf_silence", "meaning": "absence"})

        def broken(m: dict[str, Any]) -> bool:
            if m["type"] != "frame":
                return False
            radar = [s for s in m["sensors"] if s["sensor_id"] == "radar-1"]
            return bool(radar) and radar[0]["health"] == "failed" and m["detection_range_m"] == 0

        frame = until(socket, broken)
        assert frame["weather"]["rain_mm_h"] == 25 and frame["rf_silence"] == "absence"
        assert [a["action"] for a in frame["actions"]] == ["fault", "weather", "rf_silence"]
        socket.send_json({"do": "pause"})
        paused = until(socket, lambda m: m.get("playing") is False)
        assert until(socket, lambda m: m["type"] == "frame")["time"] == paused["time"]


@pytest.mark.req("SRS-REC-01")
def test_live_runs_are_recorded_and_can_be_replayed(client: TestClient, tmp_path: Path) -> None:
    client.post("/api/session", json={"scenario": "s2-fast-low", "seed": 4})
    with client.websocket_connect("/api/live") as socket:
        socket.send_json({"do": "speed", "value": 20})
        until(socket, lambda m: m.get("time", 0) > 5)
    (name,) = client.get("/api/recordings").json()
    assert client.post("/api/session", json={"recording": name}).json()["live"] is False
    with client.websocket_connect("/api/live") as socket:
        socket.send_json({"do": "pause"})
        socket.send_json({"do": "seek", "time": 4})
        assert until(socket, lambda m: m.get("time") == 4)
        socket.send_json({"do": "fault", "sensor": "radar-1", "failed": True})
        found = until(socket, lambda m: m["type"] == "problem")
        assert "cannot be changed" in found["message"]
    manifest = json.loads((tmp_path / "runs" / name / "manifest.json").read_text())
    assert manifest["complete"] is False
    assert load_recording(tmp_path / "runs" / name / "events.jsonl").times


def test_a_live_run_left_alone_equals_a_batch_run(tmp_path: Path) -> None:
    from cuas.console.session import LiveRun
    from cuas.detect.fusion import RfSilence

    scenario = load_scenario(SCENARIOS / "s1-single-inbound.yaml")
    scenario = scenario.model_copy(update={"duration_s": 20.0})
    live = LiveRun(scenario, tmp_path / "live", RfSilence.EMISSION)
    while not live.finished:
        live.advance(live.time + 0.7, lambda: False)
        live.frame(truth=True)  # looking must not change anything
    batch = run(scenario, tmp_path / "batch")
    assert json.loads((tmp_path / "live/manifest.json").read_text())["sha256"] == batch.sha256


def test_a_replay_shows_what_was_recorded(tmp_path: Path) -> None:
    scenario = load_scenario(SCENARIOS / "s1-single-inbound.yaml")
    drone = scenario.targets[0].model_copy(update={"waypoints": ((0, 1500, 100), (0, 0, 100))})
    scenario = scenario.model_copy(update={"targets": (drone,), "duration_s": 15.0})
    run(scenario, tmp_path / "run")
    events = list(read_events(tmp_path / "run/events.jsonl"))
    picture = Picture(events[0])
    for event in events[1:]:
        picture.take(event)
    frame = picture.frame()
    last = [e for e in events if e["type"] == "track" and e["time"] == 15.0]
    assert last and [t["state"] for t in frame["tracks"]] == [t["state"] for t in last]


@pytest.mark.req("SRS-NFR-10")
@pytest.mark.parametrize(
    ("body", "status"),
    [
        ({}, 422),
        ({"scenario": "s1-single-inbound", "recording": "x"}, 422),
        ({"scenario": "../secret"}, 404),
        ({"recording": "../../etc"}, 404),
        ({"scenario": "s1-single-inbound", "seed": -1}, 422),
        ({"scenario": "s1-single-inbound", "sede": 1}, 422),
    ],
)
def test_bad_requests_are_refused(client: TestClient, body: dict[str, Any], status: int) -> None:
    assert client.post("/api/session", json=body).status_code == status


@pytest.mark.req("SRS-NFR-10")
@pytest.mark.parametrize(
    "command",
    [
        "nonsense",
        '{"do": "launch"}',
        '{"do": "speed", "value": 1e9}',
        '{"do": "fault", "sensor": "radar-9", "failed": true}',
        '{"do": "fault", "sensor": "radar-1"}',
        '{"do": "weather", "weather": {"rain_mm_h": -5}}',
        '{"do": "acknowledge", "alert_id": 77}',
        '{"do": "seek", "time": 3}',
        " " * 5000,
    ],
)
def test_bad_commands_do_no_harm(client: TestClient, command: str) -> None:
    client.post("/api/session", json={"scenario": "s1-single-inbound"})
    with client.websocket_connect("/api/live") as socket:
        socket.send_text(command)
        assert until(socket, lambda m: m["type"] == "problem")["message"]
        assert until(socket, lambda m: m["type"] == "frame")["error"] is None


@pytest.mark.req("SRS-NFR-10")
def test_other_web_pages_cannot_connect(client: TestClient) -> None:
    with (
        pytest.raises(WebSocketDisconnect),
        client.websocket_connect("/api/live", headers={"origin": "https://elsewhere.example"}),
    ):
        pass
    assert client.get("/api/scenarios", headers={"host": "elsewhere.example"}).status_code == 400


class Steps:
    """A source that can only move in whole steps, each taking some real time."""

    live, finished, duration_s = True, False, 1e9
    setting: dict[str, Any] = {}  # noqa: RUF012

    def __init__(self, step_s: float, cost_s: float) -> None:
        self.step_s, self.cost_s, self.time = step_s, cost_s, 0.0

    def advance(self, until: float, give_up: Callable[[], bool]) -> None:
        while self.time < until and not give_up():
            clock.sleep(self.cost_s)
            self.time += self.step_s

    def act(self, command: object) -> None: ...

    def frame(self, *, truth: bool) -> dict[str, Any]:
        return {"time": self.time}

    def close(self) -> None: ...


@pytest.mark.req("SRS-NFR-04")
def test_a_live_run_keeps_real_time() -> None:
    session = Session(Steps(step_s=0.07, cost_s=0.0), "steps")
    begun = session.frame()["time"], clock.monotonic()
    clock.sleep(1.5)
    frame, elapsed = session.frame(), clock.monotonic() - begun[1]
    session.close()
    assert frame["time"] - begun[0] == pytest.approx(elapsed, abs=0.2)


@pytest.mark.req("SRS-NFR-04")
def test_a_computer_that_is_too_slow_is_not_hidden() -> None:
    session = Session(Steps(step_s=0.05, cost_s=0.1), "slow")  # half of real time at best
    begun = clock.monotonic()
    clock.sleep(2.5)
    frame, elapsed = session.frame(), clock.monotonic() - begun
    session.close()
    assert frame["late_s"] == pytest.approx(elapsed - frame["time"], abs=0.3)
    assert frame["late_s"] > 1


def test_page_that_closed_its_connection_is_not_reported_as_an_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    loop = asyncio.new_event_loop()
    reported: list[dict[str, Any]] = []
    monkeypatch.setattr(loop, "default_exception_handler", reported.append)
    try:
        loop.set_exception_handler(_ignore_lost_pages)
        loop.call_exception_handler({"message": "lost", "exception": ConnectionResetError()})
        assert reported == []
        loop.call_exception_handler({"message": "a real fault", "exception": ValueError()})
        assert [context["message"] for context in reported] == ["a real fault"]
    finally:
        loop.close()
