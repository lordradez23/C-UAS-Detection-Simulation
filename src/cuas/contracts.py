"""Messages exchanged between modules (SRS section 3.5).

Ground truth is deliberately absent: it lives in ``cuas.sim.truth``, which the
detection domain is forbidden to import.
"""

from dataclasses import dataclass
from enum import StrEnum
from typing import Annotated, Literal, Self

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, model_validator

from cuas.geometry import Array

SCHEMA_VERSION = 7

Probability = Annotated[float, Field(ge=0.0, le=1.0)]
Time = Annotated[float, Field(ge=0.0, description="Seconds since scenario start")]
Vector3 = tuple[float, float, float]
Matrix = tuple[tuple[float, ...], ...]


class Message(BaseModel):
    """Immutable, strictly validated base for everything sent between modules."""

    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)


class SensorKind(StrEnum):
    RADAR = "radar"
    RF = "rf"
    ACOUSTIC = "acoustic"
    EO_IR = "eo_ir"
    REMOTE_ID = "remote_id"  # receives broadcast identities; makes no plots


class ObjectClass(StrEnum):
    DRONE = "drone"
    BIRD = "bird"
    AIRCRAFT = "aircraft"
    UNKNOWN = "unknown"


# Order of the measurement vector for each sensor. Metres, radians, metres per second.
# Azimuth is clockwise from north; positive radial velocity means moving away.
MEASUREMENT_AXES: dict[SensorKind, tuple[str, ...]] = {
    SensorKind.RADAR: ("range", "azimuth", "elevation", "radial_velocity"),
    SensorKind.RF: ("azimuth",),
    SensorKind.ACOUSTIC: ("azimuth", "elevation"),
    SensorKind.EO_IR: ("azimuth", "elevation"),
}

STATE_AXES = ("x", "y", "z", "vx", "vy", "vz")


def _require_covariance(matrix: Matrix, size: int) -> None:
    if len(matrix) != size or any(len(row) != size for row in matrix):
        raise ValueError(f"covariance must be {size}x{size}")
    array = np.array(matrix)
    if not np.allclose(array, array.T):
        raise ValueError("covariance must be symmetric")
    if np.linalg.eigvalsh(array)[0] <= 0:
        raise ValueError("covariance must be positive definite")


class Plot(Message):
    """One sensor detection at one instant."""

    type: Literal["plot"] = "plot"
    sensor_id: str
    sensor_kind: SensorKind
    measured_at: Time
    arrived_at: Time
    measurement: tuple[float, ...]
    covariance: Matrix
    snr_db: float | None = None  # None where the sensor model does not compute it
    signature_ref: str | None = None

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.sensor_kind not in MEASUREMENT_AXES:
            raise ValueError(f"a {self.sensor_kind} sensor makes no plots")
        size = len(MEASUREMENT_AXES[self.sensor_kind])
        if len(self.measurement) != size:
            raise ValueError(f"{self.sensor_kind} measurement must have {size} values")
        _require_covariance(self.covariance, size)
        if self.arrived_at < self.measured_at:
            raise ValueError("a plot cannot arrive before it was measured")
        return self


class TrackStatus(StrEnum):
    TENTATIVE = "tentative"
    CONFIRMED = "confirmed"
    DELETED = "deleted"


class Track(Message):
    """A target estimate maintained over time."""

    type: Literal["track"] = "track"
    track_id: int
    time: Time
    status: TrackStatus
    state: tuple[float, float, float, float, float, float]
    covariance: Matrix
    existence: Probability | None = None  # None if the tracker does not estimate it
    emission: Probability | None = None
    class_probabilities: dict[ObjectClass, Probability]
    sensor_ids: tuple[str, ...]

    @model_validator(mode="after")
    def _check(self) -> Self:
        _require_covariance(self.covariance, len(STATE_AXES))
        if set(self.class_probabilities) != set(ObjectClass):
            raise ValueError("class_probabilities must cover every class")
        if abs(sum(self.class_probabilities.values()) - 1.0) > 1e-6:
            raise ValueError("class_probabilities must sum to 1")
        return self


class Authorisation(StrEnum):
    AUTHORISED = "authorised"
    UNAUTHORISED = "unauthorised"
    UNDETERMINED = "undetermined"


class Assessment(Message):
    """What the system makes of one confirmed track, and why (SRS section 4.6)."""

    type: Literal["assessment"] = "assessment"
    track_id: int
    time: Time
    drone_probability: Probability
    authorisation: Authorisation | None  # None if not judged to be a drone
    reason: str
    claimed_id: str | None
    zone_id: str | None  # the most severe zone it is in
    time_to_boundary_s: Annotated[float, Field(ge=0)] | None  # None if not approaching
    score: Probability  # threat, for ranking only
    contributions: dict[str, Probability]  # these add up to the score


class AlertLevel(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class AlertState(StrEnum):
    OPEN = "open"
    ACKNOWLEDGED = "acknowledged"
    CLOSED = "closed"


class Alert(Message):
    """Notification that a confirmed track is judged an unauthorised drone."""

    type: Literal["alert"] = "alert"
    alert_id: int
    track_id: int
    level: AlertLevel
    score: Probability
    reasons: Annotated[tuple[str, ...], Field(min_length=1)]
    state: AlertState
    raised_at: Time
    updated_at: Time


class SensorSite(Message):
    """What the detection domain is told about an installed sensor."""

    sensor_id: str
    sensor_kind: SensorKind
    position: Vector3
    coverage_m: Annotated[float, Field(gt=0)]
    period_s: Annotated[float, Field(gt=0)]


class SensorHealth(StrEnum):
    OK = "ok"
    DEGRADED = "degraded"
    FAILED = "failed"


class SensorStatus(Message):
    """Periodic report from a sensor, sent whether or not it detected anything."""

    type: Literal["sensor_status"] = "sensor_status"
    sensor_id: str
    sensor_kind: SensorKind
    measured_at: Time
    arrived_at: Time
    health: SensorHealth
    coverage_m: Annotated[float, Field(gt=0)]
    # Azimuth and elevation in radians, for a sensor that must be aimed.
    pointing: tuple[float, float] | None = None


class CoverageReport(Message):
    """Which sensors the tracker can rely on. Sent when that changes (SRS-TRK-07)."""

    type: Literal["coverage"] = "coverage"
    time: Time
    working: tuple[str, ...]
    lost: tuple[str, ...]
    detection_range_m: Annotated[float, Field(ge=0)]  # furthest a new target can be found


class Cue(Message):
    """Instruction to point a camera at a track, given as position and velocity."""

    type: Literal["cue"] = "cue"
    sensor_id: str
    track_id: int
    time: Time
    state: tuple[float, float, float, float, float, float]


class DwellRequest(Message):
    """Asks a radar to stare at a track long enough to see rotors or wingbeats."""

    type: Literal["dwell_request"] = "dwell_request"
    sensor_id: str
    track_id: int
    time: Time
    state: tuple[float, float, float, float, float, float]
    priority: Annotated[float, Field(ge=0)]


@dataclass(frozen=True)
class Signature:
    """How the echo's velocity content changed during one long dwell.

    Not a message, because of its size: recordings hold a ``SignatureReport`` instead.
    """

    sensor_id: str
    track_id: int
    measured_at: float
    arrived_at: float
    velocity: Array  # relative to the tracked velocity, m/s, ascending
    power_db: Array  # (velocity, time), relative to noise


class SignatureReport(Message):
    """Record of one long dwell and what the classifier made of it."""

    type: Literal["signature"] = "signature"
    sensor_id: str
    track_id: int
    measured_at: Time
    arrived_at: Time
    sha256: str  # of the signature itself
    class_probabilities: dict[ObjectClass, Probability]  # from this dwell alone


class RemoteIdReport(Message):
    """Broadcast identity as claimed by the sender. Unverified by definition.

    Only the bearing is measured, by the receiver's own antenna.
    """

    type: Literal["remote_id"] = "remote_id"
    sensor_id: str
    measured_at: Time
    arrived_at: Time
    claimed_id: Annotated[str, Field(min_length=1, max_length=40)]
    claimed_position: Vector3
    claimed_velocity: Vector3
    bearing: float  # radians, clockwise from north
    bearing_sigma: Annotated[float, Field(gt=0)]
