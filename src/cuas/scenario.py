"""Scenario files: what is simulated, validated before anything runs."""

from collections.abc import Hashable
from enum import StrEnum
from itertools import pairwise
from pathlib import Path
from typing import Annotated, Any, Literal, Self

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from cuas.contracts import SensorKind, Vector3

Positive = Annotated[float, Field(gt=0)]
NonNegative = Annotated[float, Field(ge=0)]
Fraction = Annotated[float, Field(ge=0, le=1)]
Identifier = Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9_-]*$")]


class ScenarioError(Exception):
    """The scenario file cannot be used. The message names each offending field."""


class Config(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)


class Circle(Config):
    shape: Literal["circle"]
    centre: tuple[float, float] = (0.0, 0.0)
    radius_m: Positive


class Polygon(Config):
    shape: Literal["polygon"]
    vertices: Annotated[tuple[tuple[float, float], ...], Field(min_length=3)]


class ZoneKind(StrEnum):
    CRITICAL = "critical"
    WARNING = "warning"
    SURVEILLANCE = "surveillance"


class Zone(Config):
    id: Identifier
    kind: ZoneKind
    area: Annotated[Circle | Polygon, Field(discriminator="shape")]
    floor_m: NonNegative = 0.0
    ceiling_m: Positive = 500.0

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.ceiling_m <= self.floor_m:
            raise ValueError("ceiling_m must be above floor_m")
        return self


class Site(Config):
    name: str
    zones: Annotated[tuple[Zone, ...], Field(min_length=1)]


class RadarAccuracy(Config):
    """Standard deviation of each radar measurement. Assumed, generic values."""

    range_m: Positive = 2.0
    azimuth_deg: Positive = 0.3
    elevation_deg: Positive = 0.5
    radial_velocity_mps: Positive = 0.5


class Sensor(Config):
    id: Identifier
    kind: SensorKind
    position: Vector3 = (0.0, 0.0, 0.0)
    period_s: Positive
    coverage_m: Positive
    latency_s: NonNegative = 0.0
    latency_jitter_s: NonNegative = 0.0
    radar_accuracy: RadarAccuracy | None = None

    @model_validator(mode="after")
    def _check(self) -> Self:
        if (self.kind is SensorKind.RADAR) != (self.radar_accuracy is not None):
            raise ValueError("radar_accuracy is required for a radar and invalid for other sensors")
        return self


class Platform(StrEnum):
    MULTIROTOR = "multirotor"
    FPV = "fpv"
    FIXED_WING = "fixed_wing"
    BIRD = "bird"
    AIRCRAFT = "aircraft"


# Speed limits in m/s from the SRS target set (section 2.3).
SPEED_LIMITS: dict[Platform, tuple[float, float]] = {
    Platform.MULTIROTOR: (0.0, 20.0),
    Platform.FPV: (0.0, 40.0),
    Platform.FIXED_WING: (15.0, 30.0),
    Platform.BIRD: (0.0, 20.0),
    Platform.AIRCRAFT: (40.0, 70.0),
}


class Target(Config):
    id: Identifier
    platform: Platform
    speed_mps: NonNegative
    waypoints: Annotated[tuple[Vector3, ...], Field(min_length=1)]
    start_s: NonNegative = 0.0
    emitting: bool = False
    authorised: bool = False

    @model_validator(mode="after")
    def _check(self) -> Self:
        low, high = SPEED_LIMITS[self.platform]
        if not low <= self.speed_mps <= high:
            raise ValueError(f"speed_mps must be {low:g} to {high:g} for {self.platform}")
        if any(z < 0 for _, _, z in self.waypoints):
            raise ValueError("waypoints must not be below ground")
        if any(a == b for a, b in pairwise(self.waypoints)):
            raise ValueError("consecutive waypoints must differ")
        return self


class Weather(Config):
    rain_mm_h: NonNegative = 0.0
    visibility_m: Positive = 10_000.0
    wind_mps: tuple[float, float] = (0.0, 0.0)
    ambient_noise_db: NonNegative = 45.0
    daylight: Fraction = 1.0


def _is_multiple(value: float, step: float) -> bool:
    ratio = value / step
    return round(ratio) >= 1 and abs(ratio - round(ratio)) < 1e-6


class Scenario(Config):
    name: Identifier
    description: str = ""
    seed: Annotated[int, Field(ge=0, lt=2**63)]
    duration_s: Positive
    step_s: Positive = 0.05
    report_period_s: Positive = 1.0  # how often tracks and truth are recorded for scoring
    site: Site
    sensors: Annotated[tuple[Sensor, ...], Field(min_length=1)]
    targets: tuple[Target, ...] = ()
    weather: Weather = Weather()

    @model_validator(mode="after")
    def _check(self) -> Self:
        if not _is_multiple(self.duration_s, self.step_s):
            raise ValueError("duration_s must be a multiple of step_s")
        if not _is_multiple(self.report_period_s, self.step_s):
            raise ValueError("report_period_s must be a multiple of step_s")
        for sensor in self.sensors:
            if not _is_multiple(sensor.period_s, self.step_s):
                raise ValueError(f"sensor '{sensor.id}': period_s must be a multiple of step_s")
        for label, items in (
            ("zones", self.site.zones),
            ("sensors", self.sensors),
            ("targets", self.targets),
        ):
            ids = [item.id for item in items]
            duplicates = sorted({i for i in ids if ids.count(i) > 1})
            if duplicates:
                raise ValueError(f"{label}: duplicate id {', '.join(duplicates)}")
        return self


class _UniqueKeyLoader(yaml.SafeLoader):
    """Plain YAML silently keeps the last of two equal keys; here that is an error."""

    def construct_mapping(self, node: yaml.MappingNode, deep: bool = False) -> dict[Hashable, Any]:
        keys = [self.construct_object(k, deep=True) for k, _ in node.value]
        for i, key in enumerate(keys):
            if key in keys[:i]:
                raise yaml.constructor.ConstructorError(
                    None, None, f"duplicate key '{key}'", node.value[i][0].start_mark
                )
        return super().construct_mapping(node, deep)


def parse_scenario(text: str, source: str = "scenario") -> Scenario:
    try:
        data = yaml.load(text, Loader=_UniqueKeyLoader)
        return Scenario.model_validate(data)
    except yaml.YAMLError as error:
        raise ScenarioError(f"{source}: not valid YAML: {error}") from error
    except ValidationError as error:
        lines = []
        for problem in error.errors():
            field = ".".join(map(str, problem["loc"])) or "scenario"
            lines.append(f"  {field}: {problem['msg'].removeprefix('Value error, ')}")
        raise ScenarioError("\n".join([f"{source}: invalid scenario", *lines])) from error


def load_scenario(path: Path) -> Scenario:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise ScenarioError(f"{path}: cannot read file: {error}") from error
    return parse_scenario(text, str(path))
