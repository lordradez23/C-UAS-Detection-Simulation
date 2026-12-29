"""Were the right things alerted on, and how soon?"""

import math
from dataclasses import dataclass

from cuas.airspace import ZoneKind
from cuas.contracts import AlertState, ObjectClass, Track
from cuas.evaluate.recording import Recording
from cuas.scenario import Site
from cuas.sim.truth import TruthState

PAIRING_M = 100.0  # as in GOSPA; distant tracks can be tens of metres out in height


@dataclass(frozen=True)
class RaisedAlert:
    alert_id: int
    raised_at: float
    target_id: str | None  # None if nothing was there
    object_class: ObjectClass | None
    correct: bool  # an unauthorised drone


@dataclass(frozen=True)
class IntruderOutcome:
    """What happened to one drone that was unauthorised at some time."""

    target_id: str
    confirmed_s: float | None  # first confirmed track while unauthorised
    alerted_s: float | None  # first live alert about it
    alerted_range_m: float | None
    entered_s: float | None  # first inside a critical zone

    @property
    def delay_s(self) -> float | None:
        if self.confirmed_s is None or self.alerted_s is None:
            return None
        return max(self.alerted_s - self.confirmed_s, 0.0)

    @property
    def warning_s(self) -> float | None:
        """Time between the alert and the drone entering. Negative if the alert was late."""
        if self.entered_s is None or self.alerted_s is None:
            return None
        return self.entered_s - self.alerted_s


def _nearest(track: Track, truths: list[TruthState]) -> TruthState | None:
    best = min(truths, key=lambda t: math.dist(t.state[:3], track.state[:3]), default=None)
    if best is None or math.dist(best.state[:3], track.state[:3]) > PAIRING_M:
        return None
    return best


def judge_alerts(recording: Recording) -> tuple[list[RaisedAlert], list[IntruderOutcome]]:
    """Alerts in the order raised, and every drone that was ever unauthorised.

    An alert may be raised between two samples. It is judged at the next one at which
    its track was seen.
    """
    zones = Site.model_validate(recording.header["scenario"]["site"]).zones
    critical = [zone for zone in zones if zone.kind is ZoneKind.CRITICAL]
    waiting = list(recording.alerts)
    live: dict[int, int] = {}  # track number to alert number
    raised: dict[int, RaisedAlert] = {}
    intruders: list[str] = []
    confirmed: dict[str, float] = {}
    alerted: dict[str, tuple[float, float]] = {}
    entered: dict[str, float] = {}
    times: dict[int, float] = {}
    for time in recording.times:
        while waiting and waiting[0].updated_at <= time:
            alert = waiting.pop(0)
            times.setdefault(alert.alert_id, alert.raised_at)
            if alert.state is AlertState.CLOSED:
                live.pop(alert.track_id, None)
            else:
                live[alert.track_id] = alert.alert_id
        truths = recording.truths[time]
        wrongdoers = {
            t.target_id for t in truths if t.object_class is ObjectClass.DRONE and not t.authorised
        }
        for truth in truths:
            if truth.target_id not in wrongdoers:
                continue
            if truth.target_id not in intruders:
                intruders.append(truth.target_id)
            if any(zone.contains(truth.state[:3]) for zone in critical):
                entered.setdefault(truth.target_id, time)
        for track in recording.tracks[time]:
            real = _nearest(track, truths)
            number = live.get(track.track_id)
            guilty = real is not None and real.target_id in wrongdoers
            if number is not None and number not in raised:
                raised[number] = RaisedAlert(
                    alert_id=number,
                    raised_at=times[number],
                    target_id=real.target_id if real else None,
                    object_class=real.object_class if real else None,
                    correct=guilty,
                )
            if real is not None and guilty:
                confirmed.setdefault(real.target_id, time)
                if number is not None:
                    alerted.setdefault(real.target_id, (time, math.hypot(*real.state[:2])))
    for number, moment in times.items():  # raised about a track that was never sampled again
        raised.setdefault(number, RaisedAlert(number, moment, None, None, correct=False))
    outcomes = [
        IntruderOutcome(
            target_id=name,
            confirmed_s=confirmed.get(name),
            alerted_s=alerted[name][0] if name in alerted else None,
            alerted_range_m=alerted[name][1] if name in alerted else None,
            entered_s=entered.get(name),
        )
        for name in intruders
    ]
    return sorted(raised.values(), key=lambda a: a.alert_id), outcomes
