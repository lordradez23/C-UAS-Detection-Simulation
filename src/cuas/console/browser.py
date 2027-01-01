"""The console inside a web page: the same sessions and commands, without a server.

The page's background worker calls these methods. Everything goes in and out as JSON
text, so the page receives exactly the messages that the server would send.
"""

import json
from pathlib import Path

from pydantic import ValidationError

from cuas.console.desk import Console, Start, Viewer
from cuas.console.session import Session
from cuas.scenario import ScenarioError


class BrowserConsole:
    def __init__(self, scenarios: str, runs: str) -> None:
        self._console = Console(Path(scenarios), Path(runs), threaded=False)
        self._viewer = Viewer(self._console)

    def offer(self) -> str:
        offered = {"scenarios": self._console.offered(), "recordings": self.recordings()}
        return json.dumps(offered)

    def recordings(self) -> list[str]:
        return list(self._console.recordings())

    def start(self, wanted: str) -> str:
        """Returns the setting of the new session, or what was wrong."""
        try:
            session = self._console.start(Start.model_validate_json(wanted))
        except (KeyError, ScenarioError, ValidationError, ValueError) as error:
            reason = error.args[0] if error.args else error
            return json.dumps({"type": "problem", "message": f"could not start: {reason}"})
        self._viewer.truth = False
        return json.dumps(session.setting)

    def obey(self, command: str) -> str | None:
        problem = self._viewer.obey(command)
        return json.dumps({"type": "problem", "message": problem}) if problem else None

    def tick(self) -> None:
        if self._session is not None and self._session.error is None:
            self._session.tick()

    def frame(self) -> str | None:
        if self._session is None:
            return None
        return json.dumps(self._session.frame(truth=self._viewer.truth))

    @property
    def _session(self) -> Session | None:
        return self._console.session
