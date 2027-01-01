"""One run on screen: a live simulation or a replay, kept in step with a real clock."""

import threading
import time as clock
from collections.abc import Callable
from pathlib import Path
from typing import Annotated, Any, Literal, Protocol

from pydantic import BaseModel, Field

from cuas.console.picture import Json, Picture, setting, when
from cuas.contracts import SCHEMA_VERSION
from cuas.detect.fusion import FusionSettings, RfSilence
from cuas.eventlog import EventLog, read_events
from cuas.pipeline import Pipeline
from cuas.runner import EVENTS_FILE, write_manifest
from cuas.scenario import Config, Fault, Scenario, Weather

TICK_S = 0.02
MAX_CATCH_UP_S = 0.5  # of real time; beyond this the display runs late instead


Name = Annotated[str, Field(min_length=1, max_length=64)]


class Play(Config):
    do: Literal["play"]


class Pause(Config):
    do: Literal["pause"]


class Speed(Config):
    do: Literal["speed"]
    value: Annotated[float, Field(ge=0.25, le=20)]


class Seek(Config):
    do: Literal["seek"]
    time: Annotated[float, Field(ge=0)]


class Acknowledge(Config):
    do: Literal["acknowledge"]
    alert_id: int


class Break(Config):
    do: Literal["fault"]
    sensor: Name
    failed: bool = False
    drop_fraction: Annotated[float, Field(ge=0, le=1)] = 0.0
    azimuth_bias_deg: Annotated[float, Field(ge=-30, le=30)] = 0.0
    extra_latency_s: Annotated[float, Field(ge=0, le=10)] = 0.0


class Repair(Config):
    do: Literal["repair"]
    sensor: Name


class ChangeWeather(Config):
    do: Literal["weather"]
    weather: Weather


class ChangeSilence(Config):
    do: Literal["rf_silence"]
    meaning: RfSilence


Command = Annotated[
    Play | Pause | Speed | Seek | Acknowledge | Break | Repair | ChangeWeather | ChangeSilence,
    Field(discriminator="do"),
]


class Source(Protocol):
    live: bool
    duration_s: float
    setting: Json

    @property
    def time(self) -> float: ...
    @property
    def finished(self) -> bool: ...
    def advance(self, until: float, give_up: Callable[[], bool]) -> None: ...
    def act(self, command: Command) -> None: ...
    def frame(self, *, truth: bool) -> Json: ...
    def close(self) -> None: ...


class LiveRun:
    """A simulation, recorded into ``directory`` as it goes."""

    live = True

    def __init__(self, scenario: Scenario, directory: Path, silence: RfSilence) -> None:
        directory.mkdir(parents=True)
        self._scenario, self._directory = scenario, directory
        self._log = EventLog(directory / EVENTS_FILE)
        self._picture: Picture | None = None
        self._pipeline = Pipeline(scenario, self._record, FusionSettings(rf_silence=silence))
        self.duration_s = scenario.duration_s
        self.setting = setting(scenario.model_dump(mode="json"))
        self._closed = False

    def _record(self, event: BaseModel | Json) -> None:
        data = event.model_dump(mode="json") if isinstance(event, BaseModel) else event
        self._log.append(data)
        if self._picture is None:
            self._picture = Picture(data)
        else:
            self._picture.take(data)

    @property
    def time(self) -> float:
        return self._pipeline.time

    @property
    def finished(self) -> bool:
        return self._pipeline.finished

    def advance(self, until: float, give_up: Callable[[], bool]) -> None:
        while not self.finished and self._pipeline.time + 1e-9 < until and not give_up():
            self._pipeline.step()
        if self.finished:
            self.close()

    def act(self, command: Command) -> None:
        if self._closed:
            raise ValueError("the run has ended")
        match command:
            case Acknowledge():
                self._pipeline.acknowledge(command.alert_id)
            case Break():
                effects = command.model_dump(exclude={"do"})
                self._pipeline.inject(Fault(start_s=self.time, **effects))
            case Repair():
                self._pipeline.repair(command.sensor)
            case ChangeWeather():
                self._pipeline.set_weather(command.weather)
            case ChangeSilence():
                self._pipeline.set_rf_silence(command.meaning)
            case _:
                raise ValueError("a live run cannot go back in time")

    def frame(self, *, truth: bool) -> Json:
        assert self._picture is not None  # the pipeline's first record creates it
        return self._picture.frame(self._pipeline.positions(), truth=truth)

    def close(self) -> None:
        if not self._closed:
            self._closed = True
            self._log.close()
            write_manifest(self._directory, self._scenario, self._log, complete=self.finished)


class Replay:
    """A recording, shown again exactly as it was stored."""

    live = False

    def __init__(self, directory: Path) -> None:
        self._events = list(read_events(directory / EVENTS_FILE))
        if not self._events or self._events[0].get("type") != "header":
            raise ValueError(f"{directory.name} is not a recording")
        header = self._events[0]
        if header["schema_version"] != SCHEMA_VERSION:
            raise ValueError(f"{directory.name} was recorded by another version")
        self.duration_s = float(header["scenario"]["duration_s"])
        self.setting = setting(header["scenario"])
        self._start()

    def _start(self) -> None:
        self._picture = Picture(self._events[0])
        self._next = 1
        self.time = 0.0

    @property
    def finished(self) -> bool:
        return self._next >= len(self._events)

    def advance(self, until: float, give_up: Callable[[], bool]) -> None:
        self.time = min(until, self.duration_s)
        while not self.finished:
            event = self._events[self._next]
            if when(event) > self.time + 1e-9:
                break
            self._picture.take(event)
            self._next += 1

    def act(self, command: Command) -> None:
        if not isinstance(command, Seek):
            raise ValueError("a replay cannot be changed")
        self._start()
        self.advance(command.time, lambda: False)

    def frame(self, *, truth: bool) -> Json:
        return self._picture.frame(truth=truth) | {"time": round(self.time, 3)}

    def close(self) -> None:
        pass


class Session:
    """Runs a source in its own thread. All methods may be called from any other.

    A browser has no threads. There, ``threaded`` is false and the page calls ``tick``.
    """

    def __init__(self, source: Source, name: str, *, threaded: bool = True) -> None:
        self.name = name
        self._source = source
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._playing = True
        self._speed = 1.0
        self._owed_s = 0.0  # simulated time still to run; below zero if slightly ahead
        self._lost_s = 0.0  # given up because the computer was too slow
        self.error: str | None = None
        self._before = clock.monotonic()
        self._thread: threading.Thread | None = None
        if threaded:
            self._thread = threading.Thread(target=self._run, daemon=True, name="session")
            self._thread.start()

    @property
    def setting(self) -> Json:
        return self._source.setting | {"live": self._source.live, "session": self.name}

    def _run(self) -> None:
        while not self._stop.wait(TICK_S):
            self.tick()

    def tick(self) -> None:
        """Move the source on by the real time that has passed since the last call."""
        now = clock.monotonic()
        elapsed, self._before = now - self._before, now
        try:
            with self._lock:
                if self._playing and not self._source.finished:
                    self._catch_up(now, elapsed)
        except Exception as error:
            self.error = f"{type(error).__name__}: {error}"
            raise

    def _catch_up(self, now: float, elapsed: float) -> None:
        # One step can go past the target, so what is owed can fall below zero. Carrying
        # it over in both directions keeps the simulation at the speed that was asked for.
        self._owed_s += elapsed * self._speed
        limit = MAX_CATCH_UP_S * self._speed
        if self._owed_s > limit:
            self._lost_s += self._owed_s - limit
            self._owed_s = limit
        if self._owed_s <= 0:
            return
        begun = self._source.time
        self._source.advance(begun + self._owed_s, lambda: clock.monotonic() - now > 0.2)
        self._owed_s -= self._source.time - begun
        if self._source.finished:
            self._owed_s = 0.0

    def act(self, command: Command) -> None:
        with self._lock:
            match command:
                case Play():
                    self._playing = True
                case Pause():
                    self._playing = False
                case Speed():
                    self._speed = command.value
                case Seek():
                    self._owed_s = 0.0
                    self._source.act(command)
                case _:
                    self._source.act(command)

    def frame(self, *, truth: bool = False) -> dict[str, Any]:
        with self._lock:
            return self._source.frame(truth=truth) | {
                "playing": self._playing and not self._source.finished,
                "finished": self._source.finished,
                "speed": self._speed,
                "late_s": round(max(self._owed_s, 0.0) + self._lost_s, 3),
                "error": self.error,
            }

    def close(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)
        with self._lock:
            self._source.close()
