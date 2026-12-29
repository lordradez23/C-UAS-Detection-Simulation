"""Raises, updates, acknowledges and closes alerts (SRS-THR-05).

Two things keep the operator from being flooded. A judgement must last before it raises
or closes an alert, and a track has at most one alert: if the problem returns, that
alert opens again instead of a new one appearing.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass

from cuas.contracts import Alert, AlertLevel, AlertState, Assessment, Authorisation

_ORDER = list(AlertLevel)  # least severe first


@dataclass(frozen=True)
class AlertSettings:
    raise_after: int = 2  # consecutive assessments that find an unauthorised drone
    close_after_s: float = 5.0  # without such a finding
    lost_after_s: float = 10.0  # without any track
    forget_after_s: float = 30.0  # by then the tracker has dropped it for good
    medium: float = 0.45  # score at which an alert becomes medium
    high: float = 0.70
    margin: float = 0.05  # how far a score must fall below a level to leave it
    notable_change: float = 0.1  # in score, enough to send an update


@dataclass
class _Case:
    """What is known about one track, whether or not it has raised an alert."""

    seen_at: float
    guilty_at: float = -math.inf
    streak: int = 0
    alert: Alert | None = None


class AlertManager:
    def __init__(self, settings: AlertSettings | None = None) -> None:
        self._settings = settings or AlertSettings()
        self._cases: dict[int, _Case] = {}
        self._next_id = 1

    def update(self, assessments: Sequence[Assessment], now: float) -> list[Alert]:
        """Take in the latest judgement of every track. Returns alerts that changed."""
        s = self._settings
        changed = []
        for found in assessments:
            case = self._cases.setdefault(found.track_id, _Case(now))
            case.seen_at = now
            guilty = found.authorisation is Authorisation.UNAUTHORISED
            case.streak = case.streak + 1 if guilty else 0
            if guilty:
                case.guilty_at = now
            alert = case.alert
            if guilty and (alert is None or alert.state is AlertState.CLOSED):
                if case.streak >= s.raise_after:
                    changed.append(self._open(case, found, now))
            elif alert is not None and alert.state is not AlertState.CLOSED:
                if guilty:
                    changed += self._refresh(case, alert, found, now)
                elif now - case.guilty_at >= s.close_after_s:
                    changed.append(self._close(case, alert, found.reason, now))
        for track_id, case in list(self._cases.items()):
            unseen = now - case.seen_at
            active = case.alert is not None and case.alert.state is not AlertState.CLOSED
            if case.alert is not None and active and unseen >= s.lost_after_s:
                case.streak = 0
                changed.append(self._close(case, case.alert, "track lost", now))
            if unseen >= s.forget_after_s:
                del self._cases[track_id]
        return changed

    def acknowledge(self, alert_id: int, now: float) -> Alert:
        """Record that the operator has seen an alert."""
        for case in self._cases.values():
            if case.alert is not None and case.alert.alert_id == alert_id:
                if case.alert.state is not AlertState.OPEN:
                    raise ValueError(f"alert {alert_id} is {case.alert.state}")
                case.alert = case.alert.model_copy(
                    update={"state": AlertState.ACKNOWLEDGED, "updated_at": now}
                )
                return case.alert
        raise ValueError(f"no current alert {alert_id}")

    @property
    def known(self) -> set[int]:
        """Tracks still remembered."""
        return set(self._cases)

    def _level(self, score: float, current: AlertLevel | None = None) -> AlertLevel:
        s = self._settings
        level = AlertLevel.LOW
        for candidate, limit in ((AlertLevel.MEDIUM, s.medium), (AlertLevel.HIGH, s.high)):
            held = current is not None and _ORDER.index(current) >= _ORDER.index(candidate)
            if score >= limit - (s.margin if held else 0.0):
                level = candidate
        return level

    def _open(self, case: _Case, found: Assessment, now: float) -> Alert:
        previous = case.alert
        if previous is None:
            number, self._next_id = self._next_id, self._next_id + 1
        else:
            number = previous.alert_id
        case.alert = Alert(
            alert_id=number,
            track_id=found.track_id,
            level=self._level(found.score),
            score=found.score,
            reasons=_reasons(found),
            state=AlertState.OPEN,
            raised_at=previous.raised_at if previous else now,
            updated_at=now,
        )
        return case.alert

    def _refresh(self, case: _Case, alert: Alert, found: Assessment, now: float) -> list[Alert]:
        level = self._level(found.score, alert.level)
        reasons = _reasons(found)
        worse = _ORDER.index(level) > _ORDER.index(alert.level)
        if (
            level is alert.level
            and reasons[:2] == alert.reasons[:2]  # the others change all the time
            and abs(found.score - alert.score) < self._settings.notable_change
        ):
            return []
        case.alert = alert.model_copy(
            update={
                "level": level,
                "score": found.score,
                "reasons": reasons,
                # Getting worse needs the operator's attention again.
                "state": AlertState.OPEN if worse else alert.state,
                "updated_at": now,
            }
        )
        return [case.alert]

    def _close(self, case: _Case, alert: Alert, reason: str, now: float) -> Alert:
        case.alert = alert.model_copy(
            update={
                "state": AlertState.CLOSED,
                "reasons": (f"closed: {reason}", *alert.reasons),
                "updated_at": now,
            }
        )
        return case.alert


def _reasons(found: Assessment) -> tuple[str, ...]:
    """Why, most important first."""
    where = f"inside the {found.zone_id} zone" if found.zone_id else "outside every zone"
    reasons = [found.reason, where, f"{found.drone_probability:.0%} likely to be a drone"]
    if found.time_to_boundary_s:
        reasons.append(f"{found.time_to_boundary_s:.0f} s from the boundary")
    return tuple(reasons)
