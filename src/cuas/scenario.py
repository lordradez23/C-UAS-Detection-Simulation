"""Scenario files: what is simulated, validated before anything runs."""

import math
from collections.abc import Hashable
from enum import StrEnum
from itertools import pairwise
from pathlib import Path
from typing import Annotated, Any, Self

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from cuas.airspace import ApprovedFlight, Identifier, NonNegative, Positive, Zone
from cuas.contracts import SensorKind, Vector3
from cuas.flightpath import Manoeuvre, flown_path
from cuas.terrain import Terrain, is_blocked

SPEED_OF_LIGHT = 299_792_458.0

Fraction = Annotated[float, Field(ge=0, le=1)]


class ScenarioError(Exception):
    """The scenario file cannot be used. The message names each offending field."""


class Config(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)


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


class Rf(Config):
    """Passive receiver that finds the bearing of drone radio links. All values assumed."""

    frequency_hz: Positive = 2.44e9
    bandwidth_hz: Positive = 10e6
    noise_figure_db: NonNegative = 6.0
    antenna_gain_db: float = 6.0
    beam_deg: Positive = 30.0
    bearing_floor_deg: Positive = 1.0
    threshold_db: float = 6.0  # SNR at which half of transmissions are recognised
    fading_db: Positive = 4.0  # standard deviation of received power
    obstruction_db: NonNegative = 20.0  # extra loss behind terrain or a building
    # Other transmitters, such as Wi-Fi, that are sometimes mistaken for a drone.
    background_emitters: Annotated[int, Field(ge=0)] = 3
    background_probability: Fraction = 0.02  # per emitter per report


class Acoustic(Config):
    """Microphone array that finds the direction of rotor noise. All values assumed."""

    array_gain_db: NonNegative = 12.0
    harmonic_gain_db: NonNegative = 12.0
    absorption_db_per_m: NonNegative = 0.005
    beam_deg: Positive = 20.0
    angle_floor_deg: Positive = 2.0
    threshold_db: float = 6.0
    fading_db: Positive = 3.0  # turbulence
    obstruction_db: NonNegative = 15.0
    wind_noise_db_per_mps: NonNegative = 1.5  # added above a 3 m/s breeze
    false_alarm_probability: Fraction = 0.005  # per report


class Camera(Config):
    """Steerable visible and thermal camera with a narrow view. All values assumed."""

    field_of_view_deg: Annotated[float, Field(gt=0, le=90)] = 2.0  # horizontal
    aspect_ratio: Positive = 16 / 9
    visible_pixels: Annotated[int, Field(gt=0)] = 1920
    thermal_pixels: Annotated[int, Field(gt=0)] = 640
    half_detection_pixels: Positive = 8.0  # target width at which half of frames succeed
    sharpness: Positive = 4.0  # how abruptly detection improves with size
    slew_deg_per_s: Positive = 60.0
    angle_floor_deg: Positive = 0.02
    false_alarm_probability: Fraction = 0.001  # per frame


class RemoteId(Config):
    """Receiver of broadcast identities, with a direction-finding antenna. Values assumed.

    Identities are sent at low power, so they reach less far than control links do.
    """

    frequency_hz: Positive = 2.44e9
    bandwidth_hz: Positive = 1e6
    noise_figure_db: NonNegative = 6.0
    antenna_gain_db: float = 3.0
    eirp_dbm: float = 10.0  # transmitted by the drone
    beam_deg: Positive = 60.0
    bearing_floor_deg: Positive = 3.0
    threshold_db: float = 10.0
    fading_db: Positive = 4.0
    obstruction_db: NonNegative = 20.0
    # Error of the drone's own satellite navigation, constant during a flight.
    horizontal_error_m: NonNegative = 3.0
    vertical_error_m: NonNegative = 5.0


class Fault(Config):
    """A problem with one sensor for part of the run. Effects can be combined.

    A failed sensor says so. Bias, delay and lost detections are silent, because a
    real sensor would not know.
    """

    sensor: Identifier
    start_s: NonNegative = 0.0
    end_s: Positive | None = None  # until the end if omitted
    failed: bool = False
    drop_fraction: Fraction = 0.0
    azimuth_bias_deg: float = 0.0
    extra_latency_s: NonNegative = 0.0

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.end_s is not None and self.end_s <= self.start_s:
            raise ValueError("end_s must be after start_s")
        if not (self.failed or self.drop_fraction or self.azimuth_bias_deg or self.extra_latency_s):
            raise ValueError("a fault needs at least one effect")
        return self

    def active(self, time: float) -> bool:
        return self.start_s <= time and (self.end_s is None or time < self.end_s)


_SETTINGS_FIELD = {
    SensorKind.RADAR: "radar",
    SensorKind.RF: "rf",
    SensorKind.ACOUSTIC: "acoustic",
    SensorKind.EO_IR: "camera",
    SensorKind.REMOTE_ID: "remote_id",
}


class Sensor(Config):
    id: Identifier
    kind: SensorKind
    position: Vector3 = (0.0, 0.0, 0.0)
    period_s: Positive
    coverage_m: Positive
    latency_s: NonNegative = 0.0
    latency_jitter_s: NonNegative = 0.0
    radar: Radar | None = None
    rf: Rf | None = None
    acoustic: Acoustic | None = None
    camera: Camera | None = None
    remote_id: RemoteId | None = None

    @model_validator(mode="before")
    @classmethod
    def _fill_settings(cls, data: Any) -> Any:
        """Use default settings when none are given, so a recording states every value."""
        if isinstance(data, dict) and data.get("kind") in _SETTINGS_FIELD:
            field = _SETTINGS_FIELD[data["kind"]]
            if data.get(field) is None:
                return data | {field: {}}
        return data

    @model_validator(mode="after")
    def _check(self) -> Self:
        for kind, field in _SETTINGS_FIELD.items():
            if kind is not self.kind and getattr(self, field) is not None:
                raise ValueError(f"{field} settings do not apply to a sensor of kind {self.kind}")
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


# Transmitted power of the control and video link, in dBm. Assumed.
DEFAULT_EIRP_DBM: dict[Platform, float] = dict.fromkeys(Platform, 20.0)

# Sound level 1 m away, in dB. Assumed; reviews report 70 to 80 for small multirotors.
DEFAULT_SOUND_DB: dict[Platform, float] = {
    Platform.MULTIROTOR: 75.0,
    Platform.FPV: 85.0,
    Platform.FIXED_WING: 70.0,
    Platform.BIRD: 30.0,
    Platform.AIRCRAFT: 115.0,
}

# Width seen by a camera, in metres. Assumed.
DEFAULT_SIZE_M: dict[Platform, float] = {
    Platform.MULTIROTOR: 0.35,
    Platform.FPV: 0.25,
    Platform.FIXED_WING: 1.0,
    Platform.BIRD: 0.4,
    Platform.AIRCRAFT: 10.0,
}


class Broadcast(Config):
    """The identity a drone transmits. False if the claim or the offset is."""

    claimed_id: Annotated[str, Field(min_length=1, max_length=40)]
    offset_m: Vector3 = (0.0, 0.0, 0.0)  # claimed position minus the real one


class Target(Config):
    id: Identifier
    platform: Platform
    speed_mps: NonNegative
    waypoints: Annotated[tuple[Vector3, ...], Field(min_length=1)]
    manoeuvre: Manoeuvre | None = None  # straight lines between waypoints if omitted
    start_s: NonNegative = 0.0
    emitting: bool = False  # at the start
    emission_switches_s: tuple[NonNegative, ...] = ()  # times at which transmission toggles
    broadcast: Broadcast | None = None  # sends nothing if omitted
    approval: str | None = None  # the approved flight this drone really holds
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
        if list(self.emission_switches_s) != sorted(set(self.emission_switches_s)):
            raise ValueError("emission_switches_s must increase")
        return self


class BirdStyle(StrEnum):
    FLAPPING = "flapping"
    SOARING = "soaring"  # circling on rising air with still wings


class Flock(Config):
    """Birds circling a point together, each wandering a little on its own."""

    id: Identifier
    count: Annotated[int, Field(ge=1, le=200)]
    style: BirdStyle
    centre: Vector3
    radius_m: Positive
    speed_mps: Annotated[float, Field(gt=0, le=18)]  # leaves room for wandering below 20
    spread_m: NonNegative = 20.0

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.centre[2] <= 2 * self.spread_m:
            raise ValueError("centre must be higher than twice spread_m, to stay off the ground")
        return self


class Weather(Config):
    rain_mm_h: NonNegative = 0.0
    visibility_m: Positive = 10_000.0  # through haze or fog alone; rain is added to it
    wind_mps: tuple[float, float] = (0.0, 0.0)
    ambient_noise_db: NonNegative = 45.0
    daylight: Fraction = 1.0  # contrast for the visible camera; 0 is night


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
    approved_flights: tuple[ApprovedFlight, ...] = ()  # the register the system is given
    targets: tuple[Target, ...] = ()
    flocks: tuple[Flock, ...] = ()
    faults: tuple[Fault, ...] = ()
    terrain: Terrain = Terrain()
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
        for label, ids in (
            ("zones", [zone.id for zone in self.site.zones]),
            ("sensors", [sensor.id for sensor in self.sensors]),
            ("approved_flights", [flight.id for flight in self.approved_flights]),
            ("targets and flocks", [t.id for t in self.targets] + [f.id for f in self.flocks]),
        ):
            duplicates = sorted({i for i in ids if ids.count(i) > 1})
            if duplicates:
                raise ValueError(f"{label}: duplicate id {', '.join(duplicates)}")
        sensor_ids = {sensor.id for sensor in self.sensors}
        for fault in self.faults:
            if fault.sensor not in sensor_ids:
                raise ValueError(f"faults: no sensor is called '{fault.sensor}'")
        approvals = {flight.id for flight in self.approved_flights}
        for target in self.targets:
            if target.approval is not None and target.approval not in approvals:
                raise ValueError(f"target '{target.id}': no approved flight '{target.approval}'")
        self._check_clear_of_terrain()
        return self

    def _check_clear_of_terrain(self) -> None:
        for sensor in self.sensors:
            above = (*sensor.position[:2], sensor.position[2] + 1e-3)
            if is_blocked(self.terrain, above, (*sensor.position[:2], 1e5)):
                raise ValueError(f"sensor '{sensor.id}' is inside a hill or building")
        for target in self.targets:
            try:
                path = flown_path(
                    target.waypoints, target.manoeuvre, target.speed_mps, self.terrain
                )
            except ValueError as error:
                raise ValueError(f"target '{target.id}': {error}") from error
            for start, end in pairwise(path):
                if is_blocked(self.terrain, start, end):
                    raise ValueError(f"target '{target.id}' flies through a hill or building")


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


def _read_yaml(text: str, source: str) -> Any:
    try:
        return yaml.load(text, Loader=_UniqueKeyLoader)
    except yaml.YAMLError as error:
        raise ScenarioError(f"{source}: not valid YAML: {error}") from error


def read_yaml(path: Path) -> Any:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise ScenarioError(f"{path}: cannot read file: {error}") from error
    return _read_yaml(text, str(path))


def validate(data: Any, source: str) -> Scenario:
    """``source`` says where the data came from, for error messages."""
    try:
        return Scenario.model_validate(data)
    except ValidationError as error:
        lines = []
        for problem in error.errors():
            field = ".".join(map(str, problem["loc"])) or "scenario"
            lines.append(f"  {field}: {problem['msg'].removeprefix('Value error, ')}")
        raise ScenarioError("\n".join([f"{source}: invalid scenario", *lines])) from error


def parse_scenario(text: str, source: str = "scenario") -> Scenario:
    return validate(_read_yaml(text, source), source)


def load_scenario(path: Path) -> Scenario:
    """Read a scenario. ``extends: FILE`` starts from another file and replaces whole sections."""
    data = read_yaml(path)
    if isinstance(data, dict) and "extends" in data:
        base_path = path.parent / str(data["extends"])
        base = read_yaml(base_path)
        if not isinstance(base, dict) or "extends" in base:
            raise ScenarioError(f"{base_path}: a base file must be a mapping without 'extends'")
        data = base | {key: value for key, value in data.items() if key != "extends"}
    return validate(data, str(path))
