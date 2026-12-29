"""What the radio receiver says about whether a track is a drone.

Birds do not transmit. Hearing a control link again and again from the direction of a
track is therefore strong evidence for a drone, much earlier than rotors can be seen.
Three explanations of everything heard, and not heard, from that direction compete:

* the track itself transmits;
* a fixed transmitter such as a Wi-Fi router happens to lie that way, and is mistaken
  for a drone now and then;
* nothing is there but the odd false report.

Another tracked drone in the same direction also explains the signal, so a bird passing
in front of a drone gains little. Silence proves almost nothing, since about half of
drones are assumed to be silent from the start.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np

from cuas.contracts import Plot, SensorHealth, SensorKind, SensorSite, SensorStatus, Track
from cuas.detect.sensing import Belief, believe
from cuas.geometry import Array, wrap_angle

EMITTING = 0.5  # share of drones that transmit
ROUTERS = 3  # fixed transmitters assumed around the site ...
ROUTER_RATE = 0.02  # ... and how often each is mistaken for a drone, per report
FALSE_RATE = 0.0005
UNSEEN = 0.02  # chance that a drone not being tracked transmits from the same direction
GATE = 3.0  # standard deviations of bearing
FADE = 0.98  # weight kept by older reports at each new one


@dataclass
class _Heard:
    """Log likelihood of what was heard under each explanation, and who else is there."""

    scores: Array = field(default_factory=lambda: np.zeros(3))
    width: float = 0.0  # radians within the gate, for the chance of a router
    others: float = 0.0  # chance that another tracked drone lies in this direction


class RadioEvidence:
    def __init__(self, sites: Sequence[SensorSite]) -> None:
        self._sites = {s.sensor_id: s for s in sites if s.sensor_kind is SensorKind.RF}
        self._beliefs: dict[str, Belief] = {name: believe(s) for name, s in self._sites.items()}
        self._waiting: list[tuple[SensorStatus, tuple[Plot, ...]]] = []
        self._heard: dict[int, _Heard] = {}

    def receive(self, status: SensorStatus, plots: Sequence[Plot]) -> None:
        # A failed receiver's silence says nothing.
        if status.sensor_id in self._sites and status.health is SensorHealth.OK:
            self._waiting.append((status, tuple(plots)))

    def update(self, tracks: Sequence[Track], drone_chance: Sequence[float]) -> None:
        """Weigh every report received since the last call against the present tracks."""
        reports, self._waiting = self._waiting, []
        self._heard = {t.track_id: self._heard.get(t.track_id, _Heard()) for t in tracks}
        if not tracks:
            return
        mean = np.array([t.state for t in tracks])
        covariance = np.array([t.covariance for t in tracks])
        chance = np.array(drone_chance)
        for status, plots in reports:
            belief = self._beliefs[status.sensor_id]
            then = mean.copy()
            then[:, :3] -= mean[:, 3:] * (tracks[0].time - status.measured_at)
            view = belief.view(then, covariance)
            bearing, spread = view.expected[:, 0], view.spread[:, 0, 0]
            hearing = belief.detection_probability(view, None)
            floor = math.radians(1.0) ** 2
            sigma = np.sqrt(spread + max((p.covariance[0][0] for p in plots), default=floor))
            measured = np.array([p.measurement[0] for p in plots])
            gap = np.abs(wrap_angle(measured[None] - bearing[:, None]))
            heard = (gap <= GATE * sigma[:, None]).any(axis=1)
            apart = np.abs(wrap_angle(bearing[None] - bearing[:, None]))
            beside = (apart <= GATE * sigma[:, None]) & ~np.eye(len(tracks), dtype=np.bool_)
            others = 1 - np.prod(1 - beside * chance[None], axis=1)
            for i, track in enumerate(tracks):
                rates = np.array([max(hearing[i], FALSE_RATE), ROUTER_RATE, FALSE_RATE])
                memory = self._heard[track.track_id]
                step = np.log(rates if heard[i] else 1 - rates)
                memory.scores = FADE * memory.scores + step
                memory.width = 2 * GATE * float(sigma[i])
                memory.others = float(others[i])

    def log_evidence(self, track_id: int) -> float:
        """Log of how much likelier the reports are if the track is a drone."""
        memory = self._heard.get(track_id)
        if memory is None or not memory.scores.any():
            return 0.0
        routed = min(ROUTERS * memory.width / (2 * math.pi), 0.5)
        elsewhere = 1 - (1 - UNSEEN) * (1 - memory.others)
        likelihood = np.exp(memory.scores - memory.scores.max())
        prior = np.array([elsewhere, (1 - elsewhere) * routed, (1 - elsewhere) * (1 - routed)])
        otherwise = float(prior @ likelihood)
        drone = EMITTING * float(likelihood[0]) + (1 - EMITTING) * otherwise
        return math.log(drone / otherwise)
