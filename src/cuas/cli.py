"""Command line: ``cuas validate``, ``run``, ``report``, ``experiment`` and ``console``."""

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from cuas.batch import run_experiment
from cuas.detect.classifier import Evidence
from cuas.detect.fusion import FusionSettings, RfSilence
from cuas.detect.tracker import TrackerSettings
from cuas.evaluate.recording import ReportError
from cuas.evaluate.report import Report, score
from cuas.pipeline import Settings
from cuas.runner import EVENTS_FILE, run
from cuas.scenario import Scenario, ScenarioError, load_scenario

REPORT_FILE = "report.json"


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="cuas", description="Drone detection simulation")
    commands = parser.add_subparsers(dest="command", required=True)

    validate = commands.add_parser("validate", help="check a scenario file without running it")
    validate.add_argument("scenario", type=Path)

    execute = commands.add_parser("run", help="run a scenario, record it and score it")
    execute.add_argument("scenario", type=Path)
    execute.add_argument("--seed", type=int, help="override the scenario's seed")
    execute.add_argument("--out", type=Path, help="output folder (default runs/NAME-SEED)")

    execute.add_argument(
        "--tracker",
        choices=["fusion", "radar-only"],
        default="fusion",
        help="combine all sensors (default), or the simple radar-only baseline",
    )
    execute.add_argument(
        "--rf-silence",
        type=RfSilence,
        choices=list(RfSilence),
        default=RfSilence.EMISSION,
        help="what fusion concludes when a drone is not heard (default emission)",
    )

    execute.add_argument(
        "--evidence",
        type=Evidence,
        choices=list(Evidence),
        default=Evidence.ALL,
        help="what the classifier may use: motion, signature (long radar dwells), both, "
        "all (default; both and radio) or none",
    )

    report = commands.add_parser("report", help="score a recorded run again")
    report.add_argument("directory", type=Path)

    batch = commands.add_parser("experiment", help="compare configurations over many runs")
    batch.add_argument("experiment", type=Path)
    batch.add_argument("--out", type=Path, help="output folder (default runs/NAME)")
    batch.add_argument("--runs", type=int, help="seeds per case, instead of the number in the file")
    batch.add_argument("--scenarios", type=Path, default=Path("scenarios"))

    console = commands.add_parser("console", help="open the live operator console")
    console.add_argument("--port", type=int, default=8000)
    console.add_argument(
        "--host", default="127.0.0.1", help="address to serve on (default: this computer only)"
    )
    console.add_argument("--scenarios", type=Path, default=Path("scenarios"))
    console.add_argument("--runs", type=Path, default=Path("runs"))
    return parser


def _score(directory: Path) -> Report:
    result = score(directory / EVENTS_FILE)
    text = json.dumps(result.as_dict(), indent=2) + "\n"
    (directory / REPORT_FILE).write_text(text, encoding="utf-8")
    return result


def _serve(args: argparse.Namespace) -> int:
    # Loaded only here, since the other commands do not need a web server.
    import uvicorn

    from cuas.console.server import LOCAL, create_app

    if not args.scenarios.is_dir():
        raise ScenarioError(f"{args.scenarios}: no such folder")
    app = create_app(args.scenarios, args.runs, (*LOCAL, args.host))
    print(f"Console at http://{args.host}:{args.port} (stop with Ctrl+C)")
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.command == "report":
            print(_score(args.directory))
            return 0
        if args.command == "experiment":
            if args.runs is not None and args.runs < 1:
                raise ScenarioError("--runs must be at least 1")
            out = args.out or Path("runs") / args.experiment.stem
            rows = run_experiment(args.experiment, args.scenarios, out, args.runs)
            print(f"{len(rows)} runs saved to {out}")
            return 0
        if args.command == "console":
            return _serve(args)
        scenario = load_scenario(args.scenario)
        if args.command == "validate":
            print(f"{args.scenario}: valid")
            return 0
        if args.seed is not None:
            if not 0 <= args.seed < 2**63:
                raise ScenarioError("--seed must be between 0 and 2^63 - 1")
            scenario = Scenario.model_validate(scenario.model_dump() | {"seed": args.seed})
        out = args.out or Path("runs") / f"{scenario.name}-{scenario.seed}"
        settings: Settings = TrackerSettings()
        if args.tracker == "fusion":
            settings = FusionSettings(rf_silence=args.rf_silence)
        result = run(scenario, out, settings, args.evidence)
        report = _score(out)
    except (ScenarioError, ReportError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(f"scenario {scenario.name}, seed {scenario.seed}")
    print(f"events   {result.events}")
    print(f"sha256   {result.sha256}")
    print(f"saved to {result.directory}")
    print()
    print(report)
    return 0
