from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel

from cuas.contracts import AlertState, SensorHealth
from cuas.detect.fusion import RfSilence
from cuas.detect.tracker import TrackerSettings
from cuas.pipeline import Pipeline
from cuas.scenario import Fault, Scenario, Weather, load_scenario

SCENARIOS = Path(__file__).parent.parent / "scenarios"


def record(scenario: Scenario) -> tuple[Pipeline, list[Any]]:
    events: list[Any] = []

    def keep(event: BaseModel | dict[str, Any]) -> None:
        events.append(event.model_dump(mode="json") if isinstance(event, BaseModel) else event)

    return Pipeline(scenario, keep), events


def advance(pipeline: Pipeline, seconds: float) -> None:
    for _ in range(round(seconds / pipeline.scenario.step_s)):
        pipeline.step()


@pytest.fixture(scope="module")
def near() -> Scenario:
    """One drone, first seen well inside the range of every sensor."""
    scenario = load_scenario(SCENARIOS / "s1-single-inbound.yaml")
    drone = scenario.targets[0].model_copy(update={"waypoints": ((0, 1200, 100), (0, 0, 100))})
    return scenario.model_copy(update={"targets": (drone,), "duration_s": 60.0})


def health(events: list[Any], sensor: str) -> list[str]:
    return [
        e["health"] for e in events if e["type"] == "sensor_status" and e["sensor_id"] == sensor
    ]


@pytest.mark.req("SRS-SEN-08", "SRS-UI-03")
def test_a_sensor_can_fail_and_recover_while_running(near: Scenario) -> None:
    pipeline, events = record(near)
    advance(pipeline, 3)
    pipeline.inject(Fault(sensor="radar-1", start_s=pipeline.time, failed=True))
    advance(pipeline, 3)
    assert health(events, "radar-1")[-1] == SensorHealth.FAILED
    pipeline.repair("radar-1")
    advance(pipeline, 3)
    assert health(events, "radar-1")[-1] == SensorHealth.OK
    assert [e["action"] for e in events if e["type"] == "action"] == ["fault", "repair"]
    with pytest.raises(ValueError, match="no sensor"):
        pipeline.repair("radar-9")


@pytest.mark.req("SRS-UI-03")
def test_fog_blinds_the_camera_while_running(near: Scenario) -> None:
    def seen(change: bool) -> int:
        pipeline, events = record(near)
        advance(pipeline, 20)
        if change:
            pipeline.set_weather(Weather(visibility_m=20))
        start = len(events)
        advance(pipeline, 10)
        return sum(e["type"] == "plot" and e["sensor_id"] == "eo-1" for e in events[start:])

    assert seen(False) > 20
    assert seen(True) <= 3


@pytest.mark.req("SRS-UI-03", "SRS-TRK-06")
def test_the_meaning_of_silence_can_be_switched(near: Scenario) -> None:
    pipeline, _ = record(near)
    advance(pipeline, 10)
    before = {t.track_id for t in pipeline.tracks}
    pipeline.set_rf_silence(RfSilence.ABSENCE)
    advance(pipeline, 2)
    assert before and before <= {t.track_id for t in pipeline.tracks}
    simple = Pipeline(near, lambda _: None, TrackerSettings())
    with pytest.raises(ValueError, match="radar-only"):
        simple.set_rf_silence(RfSilence.ABSENCE)


@pytest.mark.req("SRS-THR-05")
def test_acknowledging_is_recorded(near: Scenario) -> None:
    pipeline, events = record(near)
    while not any(e["type"] == "alert" for e in events):
        pipeline.step()
    first = next(e for e in events if e["type"] == "alert")
    assert pipeline.acknowledge(first["alert_id"]).state is AlertState.ACKNOWLEDGED
    assert events[-1]["state"] == "acknowledged"


def test_stops_at_the_end(near: Scenario) -> None:
    pipeline, _ = record(near.model_copy(update={"duration_s": 1.0}))
    while not pipeline.finished:
        pipeline.step()
    assert pipeline.time == pytest.approx(1.0)
    with pytest.raises(RuntimeError, match="ended"):
        pipeline.step()
