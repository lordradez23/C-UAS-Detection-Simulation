"""Saves what the console would show, as one small file per scenario.

The website plays these files at once, without starting Python. Run it with
``python -m cuas.console.saved FOLDER``.
"""

import json
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path
from typing import Any

from cuas.console.session import LiveRun
from cuas.detect.fusion import RfSilence
from cuas.scenario import Scenario, load_scenario

FRAME_S = 0.5  # the map carries tracks forward in between


def _shorter(value: Any) -> Any:
    """Millimetres and ten-thousandths are finer than any screen can show."""
    if isinstance(value, float):
        return round(value, 4)
    if isinstance(value, dict):
        return {key: _shorter(item) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [_shorter(item) for item in value]
    return value


def record(scenario: Scenario) -> dict[str, Any]:
    with tempfile.TemporaryDirectory() as folder:
        run = LiveRun(scenario, Path(folder) / "run", RfSilence.EMISSION)
        frames = []
        for index in range(round(scenario.duration_s / FRAME_S) + 1):
            run.advance(index * FRAME_S, lambda: False)
            frames.append(_shorter(run.frame(truth=True) | {"time": run.time}))
        run.close()
    return {
        "setting": run.setting | {"live": False, "session": f"saved:{scenario.name}"},
        "frames": frames,
    }


def _save(folder: Path, path: Path) -> dict[str, str]:
    scenario = load_scenario(path)
    text = json.dumps(record(scenario), separators=(",", ":"), allow_nan=False)
    (folder / f"{path.stem}.json").write_text(text, encoding="utf-8")
    return {"name": path.stem, "description": scenario.description}


def save_all(scenarios: Path, folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor() as pool:
        saved = list(pool.map(partial(_save, folder), sorted(scenarios.glob("*.yaml"))))
    (folder / "index.json").write_text(json.dumps(saved), encoding="utf-8")


if __name__ == "__main__":
    save_all(Path("scenarios"), Path(sys.argv[1]))
