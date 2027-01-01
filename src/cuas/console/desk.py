"""What the console offers and the one session it shows, whoever it is shown by.

The web server uses this, and so does the website, where there is no server.
"""

import datetime
import json
import threading
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, TypeAdapter, ValidationError

from cuas.console.session import Command, LiveRun, Replay, Session, Source
from cuas.detect.fusion import RfSilence
from cuas.runner import EVENTS_FILE
from cuas.scenario import Config, ScenarioError, load_scenario

MAX_COMMAND_BYTES = 4096


class Start(Config):
    """Start a scenario live, or show a recording."""

    scenario: str | None = None
    recording: str | None = None
    seed: Annotated[int, Field(ge=0, lt=2**63)] | None = None
    rf_silence: RfSilence = RfSilence.EMISSION


class ShowTruth(Config):
    do: Literal["truth"]
    shown: bool


_COMMAND: TypeAdapter[ShowTruth | Command] = TypeAdapter(
    Annotated[ShowTruth | Command, Field(discriminator="do")]
)


class Console:
    """The scenarios and recordings on offer, and the one session being shown."""

    def __init__(self, scenarios: Path, runs: Path, *, threaded: bool = True) -> None:
        self._scenarios, self._runs, self._threaded = scenarios, runs, threaded
        self._lock = threading.Lock()
        self.session: Session | None = None

    def offered(self) -> list[dict[str, str]]:
        """Each scenario's name, and what it shows or why it cannot be used."""
        offered = []
        for name, path in self.scenarios().items():
            try:
                offered.append({"name": name, "description": load_scenario(path).description})
            except ScenarioError as error:
                offered.append({"name": name, "description": f"cannot be used: {error}"})
        return offered

    def scenarios(self) -> dict[str, Path]:
        return {path.stem: path for path in sorted(self._scenarios.glob("*.yaml"))}

    def recordings(self) -> dict[str, Path]:
        found = [path.parent for path in self._runs.rglob(EVENTS_FILE)]
        found.sort(key=lambda p: (p / EVENTS_FILE).stat().st_mtime, reverse=True)
        return {str(path.relative_to(self._runs)): path for path in found}

    def start(self, wanted: Start) -> Session:
        # Names are looked up in the lists on offer, so no other file can be reached.
        source: Source
        if (wanted.scenario is None) == (wanted.recording is None):
            raise ValueError("choose either a scenario or a recording")
        if wanted.scenario is not None:
            path = self.scenarios().get(wanted.scenario)
            if path is None:
                raise KeyError(f"no scenario is called '{wanted.scenario}'")
            scenario = load_scenario(path)
            if wanted.seed is not None:
                scenario = scenario.model_copy(update={"seed": wanted.seed})
            stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
            name = f"live/{scenario.name}-{scenario.seed}-{stamp}"
            self._end_present()  # before the new one begins, so that the new one is the newest
            source = LiveRun(scenario, self._runs / name, wanted.rf_silence)
        else:
            name = str(wanted.recording)
            folder = self.recordings().get(name)
            if folder is None:
                raise KeyError(f"no recording is called '{name}'")
            if self.session is not None and self.session.name == name:
                self._end_present()  # its last moments may not have been written yet
            source = Replay(folder)
        with self._lock:
            old, self.session = self.session, Session(source, name, threaded=self._threaded)
        if old is not None:
            old.close()
        return self.session

    def _end_present(self) -> None:
        """It stays on screen, stopped, until the next one takes its place."""
        if self.session is not None:
            self.session.close()

    def close(self) -> None:
        with self._lock:
            if self.session is not None:
                self.session.close()
                self.session = None


class Viewer:
    """One screen, which may or may not be showing the truth."""

    def __init__(self, console: Console) -> None:
        self._console = console
        self.truth = False

    def obey(self, text: str) -> str | None:
        """Carry out a command from the page. Returns what was wrong with it, if anything."""
        if len(text) > MAX_COMMAND_BYTES:
            return "the command is too long"
        try:
            command = _COMMAND.validate_json(text)
            if isinstance(command, ShowTruth):
                self.truth = command.shown
            elif self._console.session is None:
                return "nothing is running"
            else:
                self._console.session.act(command)
        except ValidationError as error:
            problem = error.errors()[-1]
            return f"not understood: {json.dumps(problem['loc'])} {problem['msg']}"
        except ValueError as error:
            return str(error)
        return None
