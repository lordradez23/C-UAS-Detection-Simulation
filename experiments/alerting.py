"""Phase 6 check: are the right drones alerted on, soon enough, without false alarms?

    uv run python experiments/alerting.py [--figures]    # about 50 minutes on 4 cores

Every run uses a seed that played no part in choosing the alert rule (those were 3000
to 3119). ``--figures`` only redraws the figure from the tables. Writes tables and a
figure in docs/results/phase-6.
"""

import argparse
import dataclasses
import math
import tempfile
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from common import BLUE, INK, MUTED, ORANGE, ROOT, read_table, save, style, write_table
from radar_validation import poisson_interval, wilson

from cuas.airspace import ApprovedFlight, Circle
from cuas.contracts import SensorSite, Track
from cuas.detect.alerts import AlertManager
from cuas.detect.authorisation import Assessor, ThreatSettings
from cuas.evaluate.alerting import IntruderOutcome, RaisedAlert, judge_alerts
from cuas.evaluate.recording import Recording, load_recording
from cuas.runner import EVENTS_FILE, run
from cuas.scenario import Broadcast, Scenario, load_scenario

OUT = ROOT / "docs/results/phase-6"
S1 = "s1-single-inbound"
S5 = "s5-birds-only"
SILENT = "s1, never transmitting"
RUNS = 385
BIRD_HOURS = 20
SUITE_RUNS = 10
LIE_RUNS = 40
OFFSETS_M = (0, 25, 50, 75, 100, 150, 250, 500)
FIRST_SEED = 60_000
IN_TIME_S = 10.0  # SRS-PRF-06
USED = ThreatSettings().drone_confidence
SWEEP = (2.0, 4.0, 6.0, 8.0, 12.0, 16.0, 24.0, 32.0)  # confidence needed


@dataclass(frozen=True)
class Outcome:
    scenario: str
    seconds: float
    raised: list[RaisedAlert]
    intruders: list[IntruderOutcome]
    swept: dict[float, tuple[int, list[float | None]]]  # false alerts, delays


def named(name: str) -> Scenario:
    if name == SILENT:
        scenario = named(S1)
        quiet = scenario.targets[0].model_copy(update={"emitting": False})
        return scenario.model_copy(update={"targets": (quiet,)})
    return load_scenario(ROOT / f"scenarios/{name}.yaml")


def decide_again(recording: Recording, scenario: Scenario, needed: float) -> Recording:
    """The same tracks, judged with a different amount of confidence required.

    Only valid without broadcasts, which are not replayed.
    """
    sites = [
        SensorSite(
            sensor_id=s.id,
            sensor_kind=s.kind,
            position=s.position,
            coverage_m=s.coverage_m,
            period_s=s.period_s,
        )
        for s in scenario.sensors
    ]
    assessor = Assessor(sites, scenario.site.zones, (), ThreatSettings(drone_confidence=needed))
    manager, alerts = AlertManager(), []
    for time in recording.times:
        tracks: list[Track] = recording.tracks[time]
        alerts += manager.update(assessor.assess(tracks), time)
        assessor.forget(manager.known)
    return dataclasses.replace(recording, alerts=alerts)


def simulate(job: tuple[str, int, bool]) -> Outcome:
    name, seed, sweep = job
    scenario = named(name).model_copy(update={"seed": seed})
    with tempfile.TemporaryDirectory() as folder:
        run(scenario, Path(folder))
        recording = load_recording(Path(folder) / EVENTS_FILE)
    raised, intruders = judge_alerts(recording)
    swept = {}
    for needed in SWEEP if sweep else ():
        again = decide_again(recording, scenario, needed)
        if needed == USED and again.alerts != recording.alerts:
            raise RuntimeError("replaying the decisions did not reproduce the recorded alerts")
        some, others = judge_alerts(again)
        swept[needed] = (
            sum(not a.correct for a in some),
            [i.delay_s for i in others if i.confirmed_s is not None],
        )
    return Outcome(name, scenario.duration_s, raised, intruders, swept)


def lie(job: tuple[int, int]) -> bool:
    """Whether a drone that misstates its position by this much is ever caught."""
    offset, seed = job
    rng = np.random.default_rng([offset, seed])
    angle = rng.uniform(0, 2 * math.pi)
    scenario = named(S1)
    anywhere = ApprovedFlight(id="SURVEY-1", area=Circle(shape="circle", radius_m=6000))
    move = (offset * math.sin(angle), offset * math.cos(angle), 0.0)
    drone = scenario.targets[0].model_copy(
        update={"broadcast": Broadcast(claimed_id="SURVEY-1", offset_m=move)}
    )
    scenario = scenario.model_copy(
        update={"seed": seed, "targets": (drone,), "approved_flights": (anywhere,)}
    )
    with tempfile.TemporaryDirectory() as folder:
        run(scenario, Path(folder))
        recording = load_recording(Path(folder) / EVENTS_FILE)
    return any("identity mismatch" in alert.reasons[0] for alert in recording.alerts)


def in_time(delays: list[float | None]) -> int:
    return sum(delay is not None and delay <= IN_TIME_S for delay in delays)


def figure() -> None:
    rows = read_table(OUT / "trade-off.csv")
    chart, axes = plt.subplots(figsize=(6.4, 4.0), layout="constrained")
    rate = [float(r["false_alerts_per_hour"]) for r in rows]
    for column, label, colour, below in (
        ("transmitting_in_time", "Transmitting drone", BLUE, False),
        ("silent_in_time", "Silent drone", ORANGE, True),
    ):
        share = [100 * float(r[column]) for r in rows]
        axes.plot(rate, share, color=colour, lw=2, marker="o", ms=7, mec="white", mew=1.5)
        axes.annotate(
            label,
            (rate[1], share[1]),
            (0, -18 if below else 10),
            textcoords="offset points",
            color=INK,
            ha="center",
        )
        used = next(i for i, r in enumerate(rows) if float(r["confidence_needed"]) == USED)
        axes.plot(rate[used], share[used], "o", ms=14, mfc="none", mec=INK, mew=1.5)
    axes.axvline(1, color=MUTED, linewidth=1, linestyle=(0, (4, 4)))
    axes.annotate(
        "limit: 1 an hour", (1, 4), (6, 0), textcoords="offset points", color=MUTED, va="bottom"
    )
    axes.set_ylim(0, 105)
    axes.set_xlim(left=0)
    style(axes, "False alerts per hour, with 44 birds", "Alerted within 10 s of confirmation (%)")
    save(chart, OUT / "trade-off.png")


def main() -> None:
    parser = argparse.ArgumentParser(description="Measure alerts")
    parser.add_argument("--figures", action="store_true", help="only redraw the figure")
    if parser.parse_args().figures:
        figure()
        return
    OUT.mkdir(parents=True, exist_ok=True)
    bird_runs = round(BIRD_HOURS * 3600 / named(S5).duration_s)
    suite = sorted(path.stem for path in (ROOT / "scenarios").glob("s*.yaml"))
    jobs = [(S5, FIRST_SEED + i, True) for i in range(bird_runs)]
    jobs += [(name, FIRST_SEED + i, True) for name in (S1, SILENT) for i in range(RUNS)]
    # The suite uses later seeds, so its S1 and S5 rows are separate runs.
    jobs += [(name, FIRST_SEED + 1000 + i, False) for name in suite for i in range(SUITE_RUNS)]
    lies = [(offset, FIRST_SEED + 2000 + i) for offset in OFFSETS_M for i in range(LIE_RUNS)]
    with ProcessPoolExecutor() as pool:
        outcomes = list(pool.map(simulate, jobs, chunksize=2))
        caught = list(pool.map(lie, lies, chunksize=2))
    main_runs = len(jobs) - len(suite) * SUITE_RUNS
    groups: dict[str, list[Outcome]] = defaultdict(list)
    for outcome in outcomes[:main_runs]:
        groups[outcome.scenario].append(outcome)

    birds = groups[S5]
    hours = sum(o.seconds for o in birds) / 3600
    false = sum(not a.correct for o in birds for a in o.raised)
    low, high = poisson_interval(false, hours)
    rows: list[list[object]] = [
        [
            "false alerts per hour, birds only",
            f"{false} in {hours:g} h",
            f"{false / hours:.2f}",
            f"{low:.2f}",
            f"{high:.2f}",
            "at most 1.00 (upper limit)",
        ]
    ]
    for name in (S1, SILENT):
        delays = [i.delay_s for o in groups[name] for i in o.intruders if i.confirmed_s is not None]
        good = in_time(delays)
        low, high = wilson(good, len(delays))
        rows.append(
            [
                f"alerted within 10 s, {name}",
                f"{good} of {len(delays)}",
                f"{good / len(delays):.3f}",
                f"{max(low, 0.0):.3f}",
                f"{high:.3f}",
                "at least 0.900",
            ]
        )
        known = [d for d in delays if d is not None]
        rows.append(
            [
                f"alert delay in seconds, {name}",
                f"{len(known)} alerted",
                f"{np.median(known):.1f}",
                f"{np.percentile(known, 5):.1f}",
                f"{np.percentile(known, 95):.1f}",
                "5th to 95th percentile",
            ]
        )
        far = [
            i.alerted_range_m
            for o in groups[name]
            for i in o.intruders
            if i.alerted_range_m is not None
        ]
        low, middle, high = np.percentile(far, [5, 50, 95])
        rows.append(
            [
                f"range in metres when alerted, {name}",
                f"{len(far)} alerted",
                f"{middle:.0f}",
                f"{low:.0f}",
                f"{high:.0f}",
                "5th to 95th percentile",
            ]
        )
        wrong = sum(not a.correct for o in groups[name] for a in o.raised)
        rows.append(
            [f"other false alerts, {name}", f"{wrong} in {len(groups[name])} runs", "", "", "", ""]
        )
    write_table(
        OUT / "requirements.csv", ["measure", "count", "value", "low", "high", "note"], rows
    )

    rows = []
    for needed in SWEEP:
        false = sum(o.swept[needed][0] for o in birds)
        low, high = poisson_interval(false, hours)
        cells = [f"{needed:g}", f"{false / hours:.2f}", f"{low:.2f}", f"{high:.2f}"]
        for name in (S1, SILENT):
            delays = [d for o in groups[name] for d in o.swept[needed][1]]
            cells.append(f"{in_time(delays) / len(delays):.3f}")
        rows.append([*cells])
    write_table(
        OUT / "trade-off.csv",
        [
            "confidence_needed",
            "false_alerts_per_hour",
            "low",
            "high",
            "transmitting_in_time",
            "silent_in_time",
        ],
        rows,
    )

    rows = []
    for index, name in enumerate(suite):
        runs = outcomes[main_runs + index * SUITE_RUNS :][:SUITE_RUNS]
        people = [i for o in runs for i in o.intruders]
        tracked = [i for i in people if i.confirmed_s is not None]
        delays = [i.delay_s for i in tracked]
        known = [d for d in delays if d is not None]
        warnings = [i.warning_s for i in people if i.warning_s is not None]
        rows.append(
            [
                name,
                len(runs),
                sum(not a.correct for o in runs for a in o.raised),
                len(people),
                len(tracked),
                len(known),
                in_time(delays),
                f"{np.median(known):.1f}" if known else "",
                min(warnings, default=""),
            ]
        )
    write_table(
        OUT / "scenarios.csv",
        [
            "scenario",
            "runs",
            "false_alerts",
            "unauthorised_drones",
            "tracked",
            "alerted",
            "within_10_s",
            "median_delay_s",
            "shortest_warning_s",
        ],
        rows,
    )

    rows = []
    for offset in OFFSETS_M:
        found = [c for (o, _), c in zip(lies, caught, strict=True) if o == offset]
        low, high = wilson(sum(found), len(found))
        rows.append([offset, len(found), sum(found), f"{max(low, 0.0):.3f}", f"{high:.3f}"])
    write_table(OUT / "false-positions.csv", ["offset_m", "runs", "caught", "low", "high"], rows)
    figure()


if __name__ == "__main__":
    main()
