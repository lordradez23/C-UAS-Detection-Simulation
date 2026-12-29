"""What the operator sees, built from the same records that are written to disk.

A live run and a replay feed the same class, so they look the same.
"""

from collections import deque
from collections.abc import Sequence
from typing import Any

import numpy as np

from cuas.contracts import AlertState, Track

RECENT_S = 1.0  # how long a detection stays on screen
SHOWN_SIGMA = 2.0  # size of the uncertainty ellipsoid

Json = dict[str, Any]
_LEVELS = {"high": 0, "medium": 1, "low": 2}


def ellipsoid(covariance: Sequence[Sequence[float]]) -> Json:
    """Radii in metres and directions of the region that probably holds the target."""
    values, vectors = np.linalg.eigh(np.array(covariance)[:3, :3])
    if np.linalg.det(vectors) < 0:  # a mirror image cannot be drawn as a rotation
        vectors[:, 0] *= -1
    radii = SHOWN_SIGMA * np.sqrt(np.maximum(values, 0.0))
    return {"radii": radii.round(2).tolist(), "axes": vectors.T.round(4).tolist()}


def setting(scenario: Json) -> Json:
    """The part of a scenario an operator would know. Targets are left out: they are truth."""
    known = ("name", "description", "duration_s", "site", "terrain", "approved_flights", "weather")
    sensors = [
        {key: sensor[key] for key in ("id", "kind", "position", "coverage_m")}
        for sensor in scenario["sensors"]
    ]
    return {"type": "setting", **{key: scenario[key] for key in known}, "sensors": sensors}


def when(event: Json) -> float:
    """When a record was made. The few without a time happened with the one before."""
    moment: float = event["arrived_at"] if "arrived_at" in event else event.get("time", 0.0)
    return moment


class Picture:
    def __init__(self, header: Json) -> None:
        self.time = 0.0
        self.weather: Json = header["scenario"]["weather"]
        self.rf_silence: str | None = header["tracker"].get("rf_silence")
        self._tracks: list[Json] = []
        self._truth: list[Json] = []
        self._assessments: dict[int, Json] = {}
        self._assessed_at = -1.0
        self._alerts: dict[int, Json] = {}
        self._sensors: dict[str, Json] = {}
        self._detections: deque[Json] = deque()
        self._range_m: float | None = None
        self._actions: deque[Json] = deque(maxlen=20)

    def take(self, event: Json) -> None:
        self.time = max(self.time, when(event))
        match event["type"]:
            case "sample":
                self._tracks, self._truth = [], []
            case "track":
                self._tracks.append(event)
            case "truth":
                self._truth.append(event)
            case "assessment":
                if event["time"] != self._assessed_at:
                    self._assessments, self._assessed_at = {}, event["time"]
                self._assessments[event["track_id"]] = event
            case "alert":
                self._alerts[event["alert_id"]] = event
            case "sensor_status":
                self._sensors[event["sensor_id"]] = event
            case "plot":
                self._detections.append(event)
            case "coverage":
                self._range_m = event["detection_range_m"]
            case "action":
                self._act(event)

    def _act(self, event: Json) -> None:
        self._actions.append(event)
        if event["action"] == "weather":
            self.weather = event["detail"]
        elif event["action"] == "rf_silence":
            self.rf_silence = event["detail"]["meaning"]

    def frame(self, tracks: Sequence[Track] | None = None, *, truth: bool = False) -> Json:
        """``tracks`` are fresher positions than those last recorded, if there are any."""
        while self._detections and self._detections[0]["arrived_at"] < self.time - RECENT_S:
            self._detections.popleft()
        current = self._tracks
        if tracks is not None:
            current = [track.model_dump(mode="json") for track in tracks]
        alerts = sorted(
            self._alerts.values(),
            key=lambda a: (a["state"] == AlertState.CLOSED, _LEVELS[a["level"]], -a["score"]),
        )
        return {
            "type": "frame",
            "time": round(self.time, 3),
            "tracks": [self._describe(track) for track in current],
            "alerts": alerts,
            "sensors": [
                {k: s[k] for k in ("sensor_id", "health", "pointing", "arrived_at")}
                for s in self._sensors.values()
            ],
            "detections": [
                {k: d[k] for k in ("sensor_id", "sensor_kind", "measurement", "arrived_at")}
                for d in self._detections
            ],
            "detection_range_m": self._range_m,
            "weather": self.weather,
            "rf_silence": self.rf_silence,
            "actions": list(self._actions),
            # Null unless asked for, so that nobody mistakes it for something detected.
            "truth": self._truth if truth else None,
        }

    def _describe(self, track: Json) -> Json:
        known = ("track_id", "time", "state", "emission", "class_probabilities", "sensor_ids")
        return {
            **{key: track[key] for key in known},
            "uncertainty": ellipsoid(track["covariance"]),
            "assessment": self._assessments.get(track["track_id"]),
        }
