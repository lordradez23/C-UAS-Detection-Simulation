"""Serves the console page and its live data, to this computer only unless told otherwise."""

import asyncio
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager
from functools import partial
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import anyio
from anyio.to_thread import run_sync
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from cuas.console.desk import Console, Start, Viewer
from cuas.console.session import Session
from cuas.scenario import ScenarioError

STATIC = Path(__file__).parent / "static"
FRAME_S = 0.05
LOCAL = ("127.0.0.1", "localhost", "[::1]", "::1")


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
        return console.offered()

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
        viewer = Viewer(console)

        async def send() -> None:
            sent: Session | None = None
            while True:
                session = console.session
                if session is not None:
                    if session is not sent:
                        sent, viewer.truth = session, False
                        await socket.send_json(session.setting)
                    frame = await run_sync(partial(session.frame, truth=viewer.truth))
                    await socket.send_json(frame)
                await anyio.sleep(FRAME_S)

        async def receive() -> None:
            while True:
                text = await socket.receive_text()
                problem = await run_sync(viewer.obey, text)
                if problem:
                    await socket.send_json({"type": "problem", "message": problem})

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
