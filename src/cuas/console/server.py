"""Serves the console page and its live data, to this computer only unless told otherwise."""

import asyncio
import datetime
import json
import threading
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager
from functools import partial
from pathlib import Path
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit

import anyio
from anyio.to_thread import run_sync
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
from pydantic import Field, TypeAdapter, ValidationError
from starlette.middleware.trustedhost import TrustedHostMiddleware

from cuas.console.session import Command, LiveRun, Replay, Session, Source
from cuas.detect.fusion import RfSilence
from cuas.runner import EVENTS_FILE
from cuas.scenario import Config, ScenarioError, load_scenario

STATIC = Path(__file__).parent / "static"
FRAME_S = 0.05
MAX_COMMAND_BYTES = 4096
LOCAL = ("127.0.0.1", "localhost", "[::1]", "::1")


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

    def __init__(self, scenarios: Path, runs: Path) -> None:
        self._scenarios, self._runs = scenarios, runs
        self._lock = threading.Lock()
        self.session: Session | None = None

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
            source = LiveRun(scenario, self._runs / name, wanted.rf_silence)
        else:
            name = str(wanted.recording)
            folder = self.recordings().get(name)
            if folder is None:
                raise KeyError(f"no recording is called '{name}'")
            source = Replay(folder)
        with self._lock:
            old, self.session = self.session, Session(source, name)
        if old is not None:
            old.close()
        return self.session

    def close(self) -> None:
        with self._lock:
            if self.session is not None:
                self.session.close()
                self.session = None


def _same_site(socket: WebSocket) -> bool:
    """Browsers let any page open a socket, so check that ours did."""
    origin = socket.headers.get("origin")
    return origin is None or urlsplit(origin).netloc == socket.headers.get("host")


def _ignore_lost_pages(loop: asyncio.AbstractEventLoop, context: dict[str, Any]) -> None:
    """Windows reports a page that closed its connection as an error; it is not one."""
    if not isinstance(context.get("exception"), ConnectionResetError):
        loop.default_exception_handler(context)


def create_app(scenarios: Path, runs: Path, hosts: tuple[str, ...] = LOCAL) -> FastAPI:
    console = Console(scenarios, runs)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> Any:
        asyncio.get_running_loop().set_exception_handler(_ignore_lost_pages)
        yield
        console.close()

    # The interactive API pages load scripts from the internet, so they are left out.
    app = FastAPI(title="cuas", lifespan=lifespan, docs_url=None, redoc_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(hosts))
    app.state.console = console

    @app.get("/api/scenarios")
    def list_scenarios() -> list[dict[str, str]]:
        offered = []
        for name, path in console.scenarios().items():
            try:
                offered.append({"name": name, "description": load_scenario(path).description})
            except ScenarioError as error:
                offered.append({"name": name, "description": f"cannot be used: {error}"})
        return offered

    @app.get("/api/recordings")
    def list_recordings() -> list[str]:
        return list(console.recordings())

    @app.post("/api/session")
    def start(wanted: Start) -> dict[str, Any]:
        try:
            return console.start(wanted).setting
        except KeyError as error:
            raise HTTPException(404, str(error.args[0])) from error
        except (ValueError, ScenarioError) as error:
            raise HTTPException(422, str(error)) from error

    @app.websocket("/api/live")
    async def live(socket: WebSocket) -> None:
        if not _same_site(socket):
            await socket.close(code=1008)
            return
        await socket.accept()
        shown = {"truth": False}

        async def send() -> None:
            sent: Session | None = None
            while True:
                session = console.session
                if session is not None:
                    if session is not sent:
                        sent, shown["truth"] = session, False
                        await socket.send_json(session.setting)
                    frame = await run_sync(partial(session.frame, truth=shown["truth"]))
                    await socket.send_json(frame)
                await anyio.sleep(FRAME_S)

        async def receive() -> None:
            while True:
                text = await socket.receive_text()
                problem = await run_sync(obey, text)
                if problem:
                    await socket.send_json({"type": "problem", "message": problem})

        def obey(text: str) -> str | None:
            if len(text) > MAX_COMMAND_BYTES:
                return "the command is too long"
            try:
                command = _COMMAND.validate_json(text)
                if isinstance(command, ShowTruth):
                    shown["truth"] = command.shown
                elif console.session is None:
                    return "nothing is running"
                else:
                    console.session.act(command)
            except ValidationError as error:
                problem = error.errors()[-1]
                return f"not understood: {json.dumps(problem['loc'])} {problem['msg']}"
            except ValueError as error:
                return str(error)
            return None

        async with anyio.create_task_group() as group:

            async def until_closed(work: Callable[[], Awaitable[None]]) -> None:
                try:
                    await work()
                except (WebSocketDisconnect, RuntimeError):  # the page was closed
                    group.cancel_scope.cancel()

            group.start_soon(until_closed, send)
            group.start_soon(until_closed, receive)

    if STATIC.is_dir():
        app.mount("/", StaticFiles(directory=STATIC, html=True))
    return app
