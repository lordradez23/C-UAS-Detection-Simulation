import hashlib
import json
import os
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from cuas.cli import main
from cuas.contracts import Plot, SensorKind, SensorStatus
from cuas.detect.fusion import FusionSettings
from cuas.detect.tracker import TrackerSettings
from cuas.eventlog import read_events
from cuas.pipeline import Settings
from cuas.runner import run
from cuas.scenario import Fault, Scenario, load_scenario
from cuas.sim.simulator import SensorReport, Simulator

LAUNCH = "from cuas.cli import main; raise SystemExit(main())"
S1 = str(Path(__file__).parent.parent / "scenarios/s1-single-inbound.yaml")


def sensor_reports(scenario: Scenario) -> Iterator[SensorReport]:
    simulator = Simulator(scenario)
    for _ in range(simulator.steps + 1):
        yield from simulator.advance()


@pytest.mark.req("SRS-NFR-01")
def test_same_seed_gives_identical_log_in_separate_processes(tmp_path: Path) -> None:
    logs = []
    for hash_seed, threads in (("1", "1"), ("2", "4")):
        out = tmp_path / hash_seed
        subprocess.run(
            [sys.executable, "-c", LAUNCH, "run", S1, "--out", str(out)],
            env=os.environ | {"PYTHONHASHSEED": hash_seed, "OMP_NUM_THREADS": threads},
            check=True,
        )
        logs.append((out / "events.jsonl").read_bytes())
    assert logs[0] == logs[1]


def test_different_seed_gives_different_log(tmp_path: Path, reference: Scenario) -> None:
    other = reference.model_copy(update={"seed": 2})
    a, b = list(sensor_reports(reference)), list(sensor_reports(other))
    assert [r.status.arrived_at for r in a] != [r.status.arrived_at for r in b]


@pytest.mark.req("SRS-EXP-02")
def test_removing_a_sensor_leaves_the_others_unchanged(reference: Scenario) -> None:
    fewer = reference.model_copy(update={"sensors": reference.sensors[1:]})
    removed = reference.sensors[0].id
    expected = [r for r in sensor_reports(reference) if r.status.sensor_id != removed]
    assert list(sensor_reports(fewer)) == expected


def test_reports_follow_schedule_and_arrive_in_order(reference: Scenario) -> None:
    reports = [r.status for r in sensor_reports(reference)]
    arrivals = [r.arrived_at for r in reports]
    assert arrivals == sorted(arrivals)
    assert arrivals[-1] <= reference.duration_s
    for sensor in reference.sensors:
        own = [r for r in reports if r.sensor_id == sensor.id]
        times = sorted(r.measured_at for r in own)
        assert times == pytest.approx([i * sensor.period_s for i in range(len(times))])
        lowest, highest = sensor.latency_s, sensor.latency_s + sensor.latency_jitter_s
        assert all(lowest - 1e-9 <= r.arrived_at - r.measured_at <= highest + 1e-9 for r in own)
        # Only reports still in transit at the end may be missing.
        assert len(own) >= (reference.duration_s - highest) / sensor.period_s


@pytest.mark.req("SRS-REC-01")
def test_record_holds_everything_needed_to_repeat_the_run(
    tmp_path: Path, reference: Scenario
) -> None:
    result = run(reference, tmp_path)
    header, *events = read_events(tmp_path / "events.jsonl")
    manifest = json.loads((tmp_path / "manifest.json").read_text())

    assert Scenario.model_validate(header["scenario"]) == reference
    expected = list(sensor_reports(reference))
    statuses = [SensorStatus.model_validate(e) for e in events if e["type"] == "sensor_status"]
    plots = [Plot.model_validate(e) for e in events if e["type"] == "plot"]
    # The tracker points the camera, so a simulator running alone cannot repeat what it does.
    repeated = [plot for report in expected for plot in report.plots]
    assert [s.model_copy(update={"pointing": None}) for s in statuses] == [
        r.status.model_copy(update={"pointing": None}) for r in expected
    ]
    recorded, repeated = (
        [plot for plot in some if plot.sensor_kind is not SensorKind.EO_IR]
        for some in (plots, repeated)
    )
    assert len(plots) > len(recorded)
    assert recorded == repeated
    assert "tracker" in header
    digest = hashlib.sha256((tmp_path / "events.jsonl").read_bytes()).hexdigest()
    assert digest == result.sha256 == manifest["sha256"]
    assert manifest["seed"] == reference.seed
    assert manifest["events"] == result.events == len(events) + 1
    assert manifest["source_revision"]


def test_cli_runs_with_seed_override(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["run", S1, "--seed", "7", "--out", str(tmp_path)]) == 0
    assert "seed 7" in capsys.readouterr().out
    assert next(read_events(tmp_path / "events.jsonl"))["scenario"]["seed"] == 7


def test_cli_never_overwrites_a_run(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["run", S1, "--out", str(tmp_path)]) == 0
    before = (tmp_path / "events.jsonl").read_bytes()
    assert main(["run", S1, "--seed", "9", "--out", str(tmp_path)]) == 1
    assert "already contains a run" in capsys.readouterr().err
    assert (tmp_path / "events.jsonl").read_bytes() == before


def test_cli_validates(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["validate", S1]) == 0
    assert main(["validate", str(tmp_path / "absent.yaml")]) == 1
    assert main(["run", S1, "--seed", "-1", "--out", str(tmp_path)]) == 1
    assert "--seed must be" in capsys.readouterr().err


def hover_run(folder: Path, settings: Settings) -> set[float]:
    """Times in S4 at which some track is on the drone, which stops at 100 s."""
    run(load_scenario(Path(S1).with_name("s4-stop-and-hover.yaml")), folder, settings)
    return {
        e["time"]
        for e in read_events(folder / "events.jsonl")
        if e["type"] == "track" and abs(e["state"][0]) < 100 and e["state"][1] > 1000
    }


@pytest.mark.req("SRS-SEN-02")
def test_hovering_drone_is_lost_by_radar_alone(tmp_path: Path) -> None:
    near = hover_run(tmp_path, TrackerSettings())
    assert {90.0, 95.0, 99.0} <= near
    assert not [t for t in near if t > 110]


@pytest.mark.req("SRS-TRK-04", "SRS-TRK-05")
def test_hovering_drone_is_kept_by_fusion(tmp_path: Path) -> None:
    near = hover_run(tmp_path, FusionSettings())
    assert {float(t) for t in range(95, 181)} <= near


@pytest.mark.req("SRS-TRK-07")
def test_run_survives_each_sensor_failing_and_records_it(
    tmp_path: Path, reference: Scenario
) -> None:
    for sensor in reference.sensors:
        fault = Fault(sensor=sensor.id, start_s=5, end_s=20, failed=True)
        scenario = reference.model_copy(update={"faults": (fault,), "duration_s": 30.0})
        run(scenario, tmp_path / sensor.id)
        events = read_events(tmp_path / sensor.id / "events.jsonl")
        lost = [e["lost"] for e in events if e["type"] == "coverage"]
        # The receiver of identities plays no part in tracking.
        tracking = sensor.kind is not SensorKind.REMOTE_ID
        assert lost == ([[sensor.id], []] if tracking else [])


def test_cli_offers_the_radar_only_baseline(tmp_path: Path) -> None:
    assert main(["run", S1, "--tracker", "radar-only", "--out", str(tmp_path)]) == 0
    header = next(read_events(tmp_path / "events.jsonl"))
    assert header["tracker"]["type"] == "TrackerSettings"
