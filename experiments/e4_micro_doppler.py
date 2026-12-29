"""E4: does the radar signature of rotors cut false alerts caused by birds? (hypothesis H3)

    uv run python experiments/e4_micro_doppler.py    # about 70 minutes on 4 cores

A stricter alert rule always gives fewer false alerts and finds fewer drones, so the
kinds of evidence are compared at the same detection rate. On tuning seeds, each kind
gets the strictest rule that still alerts on 90% of silent drones before they come
within 1.5 km, the warning zone. False alerts are then counted on new seeds.
Radio evidence is left out, since it would hide what the radar adds.
"""

import tempfile
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from alerting import S5, SILENT, decide_again, named
from common import ROOT, write_table

from cuas.detect.classifier import Evidence
from cuas.evaluate.alerting import judge_alerts
from cuas.evaluate.recording import load_recording
from cuas.evaluate.report import score
from cuas.evaluate.statistics import bootstrap_mean, poisson_rate, sign_flip_p, wilson
from cuas.runner import EVENTS_FILE, run

OUT = ROOT / "docs/results/phase-7/e4-micro-doppler"
KINDS = {
    "motion only": Evidence.MOTION,
    "signature only": Evidence.SIGNATURE,
    "both": Evidence.BOTH,
}
TUNING_SEED, TUNING_RUNS = 74_000, 100
FIRST_SEED, DRONE_RUNS, BIRD_RUNS = 75_000, 200, 120
WANTED = 0.90
IN_TIME_M = 1500.0
RULES = tuple(round(1.3**k, 2) for k in range(36))  # confidence needed, 1 to 9700


@dataclass(frozen=True)
class Outcome:
    kind: str
    scenario: str
    seed: int
    seconds: float
    confirmed_m: float | None
    found: dict[float, bool]  # by rule, whether every drone was alerted on in time
    false_alerts: dict[float, int]


def simulate(job: tuple[str, str, int, tuple[float, ...]]) -> Outcome:
    kind, name, seed, rules = job
    scenario = named(name).model_copy(update={"seed": seed})
    with tempfile.TemporaryDirectory() as folder:
        run(scenario, Path(folder), None, KINDS[kind])
        recording = load_recording(Path(folder) / EVENTS_FILE)
        confirmed = score(Path(folder) / EVENTS_FILE).first_confirmed_range_m
    found, false = {}, {}
    for rule in rules:
        alerts, intruders = judge_alerts(decide_again(recording, scenario, rule))
        false[rule] = sum(not a.correct for a in alerts)
        found[rule] = all((i.alerted_range_m or 0.0) >= IN_TIME_M for i in intruders)
    return Outcome(kind, name, seed, scenario.duration_s, confirmed, found, false)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor() as pool:
        tuning = list(
            pool.map(
                simulate,
                [(k, SILENT, TUNING_SEED + i, RULES) for k in KINDS for i in range(TUNING_RUNS)],
                chunksize=4,
            )
        )
        chosen: dict[str, float] = {}
        rows: list[list[object]] = []
        for kind in KINDS:
            runs = [o for o in tuning if o.kind == kind]
            share = {rule: sum(o.found[rule] for o in runs) / len(runs) for rule in RULES}
            good = [rule for rule in RULES if share[rule] >= WANTED]
            chosen[kind] = max(good, default=RULES[0])
            rows += [[kind, rule, f"{share[rule]:.2f}", rule == chosen[kind]] for rule in RULES]
        write_table(
            OUT / "tuning.csv", ["evidence", "confidence_needed", "found_in_time", "chosen"], rows
        )
        jobs = [(k, S5, FIRST_SEED + i, (chosen[k],)) for i in range(BIRD_RUNS) for k in KINDS]
        jobs += [
            (k, SILENT, FIRST_SEED + i, (chosen[k],)) for i in range(DRONE_RUNS) for k in KINDS
        ]
        outcomes = list(pool.map(simulate, jobs, chunksize=2))

    counts: dict[str, dict[int, int]] = defaultdict(dict)
    rows = []
    for kind, rule in chosen.items():
        birds = [o for o in outcomes if (o.kind, o.scenario) == (kind, S5)]
        drones = [o for o in outcomes if (o.kind, o.scenario) == (kind, SILENT)]
        counts[kind] = {o.seed: o.false_alerts[rule] for o in birds}
        rate = poisson_rate(sum(counts[kind].values()), sum(o.seconds for o in birds) / 3600)
        found = wilson(sum(o.found[rule] for o in drones), len(drones))
        reach = wilson(sum((o.confirmed_m or 0.0) >= 3000 for o in drones), len(drones))
        row: list[object] = [kind, rule, rate.n]
        for estimate in (rate, found, reach):
            row += [f"{v:.3f}" for v in (estimate.value, estimate.low, estimate.high)]
        rows.append(row)
    columns = [
        f"{name}{suffix}"
        for name in ("false_alerts_per_hour", "found_in_time", "confirmed_by_3_km")
        for suffix in ("", "_low", "_high")
    ]
    write_table(
        OUT / "results.csv", ["evidence", "confidence_needed", "false_alerts", *columns], rows
    )
    rows = []
    per_hour = 3600 / named(S5).duration_s
    for first, second in (("both", "motion only"), ("both", "signature only")):
        change = [per_hour * (counts[first][s] - counts[second][s]) for s in counts[first]]
        found = bootstrap_mean(change)
        rows.append(
            [first, second, found.n]
            + [f"{v:.3f}" for v in (found.value, found.low, found.high)]
            + [f"{sign_flip_p(change):.4f}"]
        )
    write_table(
        OUT / "differences.csv",
        ["evidence", "minus", "pairs", "false_alerts_per_hour", "low", "high", "p"],
        rows,
    )


if __name__ == "__main__":
    main()
