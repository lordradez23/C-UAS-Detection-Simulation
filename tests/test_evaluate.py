import json
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from stonesoup.metricgenerator.ospametric import GOSPAMetric
from stonesoup.types.state import State

from cuas.cli import main
from cuas.contracts import (
    SCHEMA_VERSION,
    Alert,
    AlertLevel,
    AlertState,
    ObjectClass,
    Track,
    TrackStatus,
)
from cuas.evaluate.alerting import judge_alerts
from cuas.evaluate.gospa import gospa
from cuas.evaluate.identity import identify
from cuas.evaluate.recording import ReportError, load_recording
from cuas.evaluate.report import score
from cuas.eventlog import EventLog
from cuas.runner import run
from cuas.scenario import Scenario, load_scenario
from cuas.sim.truth import TruthState

coordinate = st.floats(-150, 150)
positions = st.lists(st.tuples(coordinate, coordinate, coordinate), max_size=6)


def array(points: Any) -> np.ndarray[Any, np.dtype[np.float64]]:
    return np.array(points, dtype=np.float64).reshape(-1, 3)


@pytest.mark.parametrize(
    ("truths", "tracks", "distance", "missed", "false"),
    [
        ([], [], 0, 0, 0),
        ([(0, 0, 0)], [(3, 4, 0)], 5, 0, 0),
        ([(0, 0, 0)], [], 100 / 2**0.5, 1, 0),
        ([], [(0, 0, 0)], 100 / 2**0.5, 0, 1),
        ([(0, 0, 0)], [(500, 0, 0)], 100, 1, 1),
        # Best overall pairing, not greedy nearest neighbour.
        ([(0, 0, 0), (10, 0, 0)], [(9, 0, 0), (19, 0, 0)], (81 + 81) ** 0.5, 0, 0),
    ],
)
def test_gospa_hand_worked(
    truths: Any, tracks: Any, distance: float, missed: int, false: int
) -> None:
    result = gospa(array(truths), array(tracks), cutoff=100)
    assert result.distance == pytest.approx(distance)
    assert (result.missed, result.false) == (missed, false)


@settings(deadline=None)
@given(positions, positions)
def test_gospa_agrees_with_stone_soup(truths: Any, tracks: Any) -> None:
    now = datetime(2027, 1, 1)
    x, y = ([State(list(p), timestamp=now) for p in points] for points in (truths, tracks))
    if not x and not y:
        return
    reference, _ = GOSPAMetric(p=2, c=100).compute_gospa_metric(y, x)
    ours = gospa(array(truths), array(tracks), cutoff=100)
    assert ours.distance == pytest.approx(float(reference.value["distance"]), abs=1e-6)


@pytest.mark.parametrize(("cutoff", "order"), [(0, 2), (100, 0.5)])
def test_gospa_rejects_bad_parameters(cutoff: float, order: float) -> None:
    with pytest.raises(ValueError, match="cutoff must be positive"):
        gospa(array([]), array([]), cutoff, order)


def record(
    path: Path,
    reference: Scenario,
    offsets: dict[float, float | None],
    ids: dict[float, int] | None = None,
    called: ObjectClass = ObjectClass.UNKNOWN,
    really: ObjectClass = ObjectClass.DRONE,
) -> Path:
    """A recording with one target closing on the site and a track offset to its east."""
    with EventLog(path) as log:
        scenario = reference.model_dump(mode="json")
        log.append({"type": "header", "schema_version": SCHEMA_VERSION, "scenario": scenario})
        for time, offset in offsets.items():
            y = 3000 - 1000 * time
            log.append({"type": "sample", "time": time})
            log.append(
                TruthState(
                    target_id="t",
                    time=time,
                    object_class=really,
                    state=(0, y, 0, 0, 0, 0),
                    emitting=True,
                    authorised=False,
                )
            )
            if offset is not None:
                log.append(
                    Track(
                        track_id=(ids or {}).get(time, 1),
                        time=time,
                        status=TrackStatus.TENTATIVE if time == 0 else TrackStatus.CONFIRMED,
                        state=(offset, y, 0, 0, 0, 0),
                        covariance=tuple(tuple(row) for row in np.eye(6).tolist()),
                        class_probabilities={c: float(c is called) for c in ObjectClass},
                        sensor_ids=("r",),
                    )
                )
    return path


def test_report_scores_only_confirmed_tracks(tmp_path: Path, reference: Scenario) -> None:
    # Tentative at 3 km, 6 m error at 2 km, 8 m at 1 km, wildly wrong at the centre.
    path = record(tmp_path / "e", reference, {0.0: 0.0, 1.0: 6.0, 2.0: 8.0, 3.0: 400.0})
    report = score(path)
    assert report.samples == 4
    assert report.mean_gospa_m == pytest.approx((100 / 2**0.5 + 6 + 8 + 100) / 4)
    assert report.missed_fraction == 0.5
    assert report.false_track_samples == 1
    assert (report.first_confirmed_s, report.first_confirmed_range_m) == (1.0, 2000.0)
    assert report.horizontal_rmse_m == pytest.approx(50**0.5)
    assert report.horizontal_rmse_1_to_2_km_m == pytest.approx(50**0.5)


def test_report_says_how_steadily_a_drone_was_followed(tmp_path: Path, reference: Scenario) -> None:
    # Not yet confirmed, tracked, lost, tracked again under a new number.
    offsets = {0.0: 0.0, 1.0: 6.0, 2.0: None, 3.0: 5.0}
    report = score(record(tmp_path / "e", reference, offsets, ids={3.0: 2}))
    assert report.drone_continuity == pytest.approx(2 / 3)
    assert report.drone_track_ids == 2


@pytest.mark.req("SRS-CLS-01")
def test_report_says_how_often_birds_pass_for_drones(tmp_path: Path, reference: Scenario) -> None:
    offsets: dict[float, float | None] = {1.0: 6.0, 2.0: 8.0}
    drone, bird = ObjectClass.DRONE, ObjectClass.BIRD
    path = record(tmp_path / "a", reference, offsets, called=drone, really=bird)
    assert (score(path).birds_called_drones, score(path).drones_called_drones) == (1, None)
    path = record(tmp_path / "b", reference, offsets, called=bird)
    assert (score(path).birds_called_drones, score(path).drones_called_drones) == (None, 0)


def test_tracks_are_paired_with_the_real_object(tmp_path: Path, reference: Scenario) -> None:
    offsets: dict[float, float | None] = {
        0.0: 1.0,
        1.0: 6.0,
        2.0: 80.0,
        3.0: 5.0,
    }  # the first is tentative
    found = identify(record(tmp_path / "e", reference, offsets))
    assert [(s.track.time, s.target_id, s.confirmed_s) for s in found] == [
        (1, "t", 0),
        (3, "t", 2),
    ]


def test_report_says_when_nothing_was_measured(tmp_path: Path, reference: Scenario) -> None:
    report = score(record(tmp_path / "e", reference, {0.0: None}))
    assert report.horizontal_rmse_m is None
    assert "not measured" in str(report)


@pytest.mark.parametrize(
    "first_line", ["", '{"type":"track"}', '{"type":"header","schema_version":1}']
)
def test_unusable_recording_is_refused(tmp_path: Path, first_line: str) -> None:
    path = tmp_path / "events.jsonl"
    path.write_text(first_line)
    with pytest.raises(ReportError):
        score(path)
    assert main(["report", str(tmp_path)]) == 1


def test_run_is_scored_and_can_be_scored_again(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    s1 = Path(__file__).parent.parent / "scenarios/s1-single-inbound.yaml"
    assert main(["run", str(s1), "--out", str(tmp_path)]) == 0
    assert "mean GOSPA" in capsys.readouterr().out
    saved = (tmp_path / "report.json").read_text()
    (tmp_path / "report.json").unlink()
    assert main(["report", str(tmp_path)]) == 0
    assert (tmp_path / "report.json").read_text() == saved
    assert json.loads(saved)["mean_gospa_m"] < 100


@pytest.mark.req("SRS-PRF-06")
def test_alerts_are_judged_against_the_truth(tmp_path: Path, reference: Scenario) -> None:
    """The drone is confirmed at 1 s, alerted on at 2 s and inside the critical zone at 3 s."""
    path = record(tmp_path / "e", reference, dict.fromkeys((0.0, 1.0, 2.0, 3.0), 6.0))

    def alert(number: int, track_id: int, time: float) -> Alert:
        return Alert(
            alert_id=number,
            track_id=track_id,
            level=AlertLevel.LOW,
            score=0.4,
            reasons=("unidentified",),
            state=AlertState.OPEN,
            raised_at=time,
            updated_at=time,
        )

    lines = path.read_text().splitlines(keepends=True)
    extra = [alert(1, 1, 1.5).model_dump_json() + "\n", alert(2, 99, 2.5).model_dump_json() + "\n"]
    path.write_text("".join(lines + extra))
    recording = load_recording(path)
    raised, (intruder,) = judge_alerts(recording)
    assert [(a.raised_at, a.target_id, a.correct) for a in raised] == [
        (1.5, "t", True),
        (2.5, None, False),
    ]
    assert (intruder.confirmed_s, intruder.alerted_s, intruder.entered_s) == (1, 2, 3)
    assert (intruder.delay_s, intruder.warning_s, intruder.alerted_range_m) == (1, 1, 1000)
    report = score(path)
    assert (report.alerts, report.false_alerts, report.intruders_alerted) == (2, 1, 1)


@pytest.mark.req("SRS-THR-01", "SRS-THR-02", "SRS-THR-03", "SRS-SCN-09")
def test_scenario_s8_tells_the_survey_from_the_impostor(tmp_path: Path) -> None:
    scenarios = Path(__file__).parent.parent / "scenarios"
    run(load_scenario(scenarios / "s8-authorised-and-false.yaml"), tmp_path)
    recording = load_recording(tmp_path / "events.jsonl")
    raised, _ = judge_alerts(recording)
    assert all(alert.correct for alert in raised)
    reasons = {alert.reasons[0].split(":")[0] for alert in recording.alerts}
    assert reasons == {"identity mismatch", "outside approval of SURVEY-1"}
    # The survey raises nothing until it really leaves its area.
    strayed = min(
        t
        for t in recording.times
        for x in recording.truths[t]
        if x.target_id == "survey" and not x.authorised
    )
    (alert,) = [a for a in raised if a.target_id == "survey"]
    assert strayed <= alert.raised_at <= strayed + 10
