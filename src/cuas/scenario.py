"""Scenario files: what is simulated, validated before anything runs."""

import math
from collections.abc import Hashable
from enum import StrEnum
from itertools import pairwise
from pathlib import Path
from typing import Annotated, Any, Literal, Self

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from cuas.contracts import SensorKind, Vector3

SPEED_OF_LIGHT = 299_792_458.0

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


class RadarModel(StrEnum):
    IDEAL = "ideal"  # noise, but no misses, false alarms or clutter; for checking the tracker
    PHYSICAL = "physical"  # radar equation, fluctuation, false alarms, clutter, Doppler notch


class Radar(Config):
    """A generic X-band radar with four fixed panels (SRS appendix A.1). All values assumed."""

    model: RadarModel = RadarModel.PHYSICAL

    frequency_hz: Positive = 9.4e9
    average_power_w: Positive = 10.0
    antenna_gain_db: float = 28.5
    bandwidth_hz: Positive = 30e6
    pulse_rate_hz: Positive = 10e3
    search_dwell_s: Positive = 10e-3
    track_dwell_s: Positive = 100e-3
    noise_figure_db: NonNegative = 5.0
    losses_db: NonNegative = 8.0
    false_alarm_probability: Annotated[float, Field(gt=0, lt=1)] = 1e-6

    azimuth_beam_deg: Annotated[float, Field(gt=0, le=90)] = 4.0
    elevation_beam_deg: Annotated[float, Field(gt=0, le=90)] = 10.0
    elevation_max_deg: Annotated[float, Field(gt=0, le=90)] = 30.0

    # Returns slower than this are removed with the ground clutter.
    notch_mps: NonNegative = 2.0
    # Wind-blown vegetation and similar, whose motion sometimes exceeds the notch.
    clutter_points: Annotated[int, Field(ge=0)] = 20
    clutter_range_m: Positive = 2000.0
    clutter_speed_sigma_mps: NonNegative = 1.0

    # Error floor (calibration, propagation) that remains however strong the echo is.
    range_floor_m: Positive = 2.0
    azimuth_floor_deg: Positive = 0.3
    elevation_floor_deg: Positive = 0.5
    velocity_floor_mps: Positive = 0.5

    @property
    def wavelength_m(self) -> float:
        return SPEED_OF_LIGHT / self.frequency_hz

    @property
    def range_resolution_m(self) -> float:
        return SPEED_OF_LIGHT / (2 * self.bandwidth_hz)

    @property
    def velocity_resolution_mps(self) -> float:
        return self.wavelength_m / (2 * self.search_dwell_s)

    @property
    def max_speed_mps(self) -> float:
        """Radial speeds beyond this appear at a false, aliased value."""
        return self.wavelength_m * self.pulse_rate_hz / 4

    @property
    def max_range_m(self) -> float:
        return SPEED_OF_LIGHT / (2 * self.pulse_rate_hz)

    @property
    def beams_per_panel(self) -> int:
        return math.ceil(90 / self.azimuth_beam_deg) * math.ceil(
            self.elevation_max_deg / self.elevation_beam_deg
        )

    @property
    def search_time_s(self) -> float:
        """Time one panel needs to search its quarter of the sky once."""
        return self.beams_per_panel * self.search_dwell_s


class Sensor(Config):
    id: Identifier
    kind: SensorKind
    position: Vector3 = (0.0, 0.0, 0.0)
    period_s: Positive
    coverage_m: Positive
    latency_s: NonNegative = 0.0
    latency_jitter_s: NonNegative = 0.0
    radar: Radar | None = None

    @model_validator(mode="after")
    def _check(self) -> Self:
        if (self.kind is SensorKind.RADAR) != (self.radar is not None):
            raise ValueError("radar settings are required for a radar and invalid otherwise")
        if self.radar is not None:
            if self.radar.search_time_s > self.period_s:
                raise ValueError(
                    f"one search takes {self.radar.search_time_s:.2f} s, longer than period_s"
                )
            if self.coverage_m > self.radar.max_range_m:
                raise ValueError(
                    f"coverage_m exceeds the unambiguous range, {self.radar.max_range_m:.0f} m"
                )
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


# Mean radar cross-section in m^2, from the SRS target set. Assumed except multirotor.
DEFAULT_RCS: dict[Platform, float] = {
    Platform.MULTIROTOR: 0.01,
    Platform.FPV: 0.007,
    Platform.FIXED_WING: 0.02,
    Platform.BIRD: 0.005,
    Platform.AIRCRAFT: 3.0,
}


class Target(Config):
    id: Identifier
    platform: Platform
    speed_mps: NonNegative
    waypoints: Annotated[tuple[Vector3, ...], Field(min_length=1)]
    start_s: NonNegative = 0.0
    emitting: bool = False
    authorised: bool = False
    rcs_m2: Positive | None = None  # platform default if omitted

    @property
    def mean_rcs_m2(self) -> float:
        return self.rcs_m2 or DEFAULT_RCS[self.platform]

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
