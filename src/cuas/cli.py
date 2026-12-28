"""Command line: ``cuas validate`` and ``cuas run``."""

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from cuas.runner import run
from cuas.scenario import Scenario, ScenarioError, load_scenario


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="cuas", description="Drone detection simulation")
    commands = parser.add_subparsers(dest="command", required=True)

    validate = commands.add_parser("validate", help="check a scenario file without running it")
    validate.add_argument("scenario", type=Path)

    execute = commands.add_parser("run", help="run a scenario and record it")
    execute.add_argument("scenario", type=Path)
    execute.add_argument("--seed", type=int, help="override the scenario's seed")
    execute.add_argument("--out", type=Path, help="output folder (default runs/NAME-SEED)")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        scenario = load_scenario(args.scenario)
        if args.command == "validate":
            print(f"{args.scenario}: valid")
            return 0
        if args.seed is not None:
            if not 0 <= args.seed < 2**63:
                raise ScenarioError("--seed must be between 0 and 2^63 - 1")
            scenario = Scenario.model_validate(scenario.model_dump() | {"seed": args.seed})
        out = args.out or Path("runs") / f"{scenario.name}-{scenario.seed}"
        result = run(scenario, out)
    except (ScenarioError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(f"scenario {scenario.name}, seed {scenario.seed}")
    print(f"events   {result.events}")
    print(f"sha256   {result.sha256}")
    print(f"saved to {result.directory}")
    return 0
