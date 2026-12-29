"""Decides what each track is: drone, bird, aircraft or, for now, unknown.

Three kinds of evidence are weighed, each as how much likelier it makes one class than
an even guess:

* motion: how the track has moved over its last 20 seconds;
* signature: rotors or wingbeats seen in long radar dwells, added up over dwells;
* radio: whether a control link is heard from its direction.

"Unknown" is a fourth possibility for which the evidence says nothing either way. It
starts certain and shrinks once something else explains the evidence better. Every
class is taken as equally common beforehand, because real traffic at a site is unknown.
"""

import json
from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import StrEnum

import numpy as np

from cuas.contracts import ObjectClass, Plot, SensorSite, SensorStatus, Signature, Track
from cuas.detect.features import MOTION_FEATURES, motion_features
from cuas.detect.models import CLASSES, FOLDER, load_forest, load_network, softmax
from cuas.detect.radio import RadioEvidence
from cuas.geometry import Array

HISTORY = 20  # samples, one a second
FADE = 0.98  # weight kept by older signatures at each new one
UNKNOWN_PRIOR = 0.1
FORGET_S = 30.0  # state of a track not seen for this long is discarded


class Evidence(StrEnum):
    ALL = "all"
    BOTH = "both"  # motion and signature, without radio
    MOTION = "motion"
    SIGNATURE = "signature"
    NONE = "none"


@dataclass(frozen=True)
class Pooling:
    """How far to trust each kind of evidence. Fitted on validation runs.

    ``repeat`` is how alike the opinions of dwells on one object are: 0 means each is
    fresh evidence, 1 that they all say the same thing and only their average counts.
    A distant drone, for example, looks a little like a bird in every single dwell.
    """

    motion: float
    signature: float
    repeat: float


def load_pooling(evidence: Evidence) -> Pooling:
    fitted = json.loads((FOLDER / "pooling.json").read_text(encoding="utf-8"))
    # Radio evidence comes from a stated model of the receiver, so it needs no fitting.
    return Pooling(**fitted[Evidence.BOTH if evidence is Evidence.ALL else evidence])


def pool(
    motion: Array | None, signature: Array, dwells: float, weights: Pooling, radio: float = 0.0
) -> Array:
    """Probabilities of each class and, last, of unknown.

    ``motion`` holds class probabilities, or is None if not available; ``signature`` is
    the sum of log evidence over ``dwells`` dwells; ``radio`` is log evidence for a drone.
    """
    score = weights.signature * signature / (1 + weights.repeat * max(dwells - 1, 0))
    if motion is not None:
        score = score + weights.motion * log_evidence(motion)
    score = score + radio * np.array([c is ObjectClass.DRONE for c in CLASSES])
    prior = np.log([(1 - UNKNOWN_PRIOR) / len(CLASSES)] * len(CLASSES) + [UNKNOWN_PRIOR])
    return softmax(prior + np.append(score, 0.0))


def log_evidence(probabilities: Array) -> Array:
    """How much likelier than an even guess, with a limit on what one opinion can say."""
    return np.asarray(np.log(np.maximum(probabilities, 0.01) * len(CLASSES)), dtype=np.float64)


@dataclass
class _Memory:
    history: deque[Track] = field(default_factory=lambda: deque(maxlen=HISTORY))
    signature: Array = field(default_factory=lambda: np.zeros(len(CLASSES)))
    dwells: float = 0.0  # faded like the evidence itself
    last_seen: float = 0.0
    motion: Array | None = None
    drone_chance: float = 0.0  # as last judged


class Classifier:
    def __init__(self, evidence: Evidence = Evidence.ALL, sites: Sequence[SensorSite] = ()) -> None:
        self._evidence = evidence
        self._memory: dict[int, _Memory] = {}
        self._radio = RadioEvidence(sites if evidence is Evidence.ALL else ())
        if evidence is Evidence.NONE:
            return
        self._motion_model = load_forest("motion", MOTION_FEATURES)
        self._signature_model = load_network("signature-network")
        self._pooling = load_pooling(evidence)

    @property
    def wants_signatures(self) -> bool:
        return self._evidence in (Evidence.ALL, Evidence.BOTH, Evidence.SIGNATURE)

    def hear(self, status: SensorStatus, plots: Sequence[Plot]) -> None:
        """Take in a sensor report. Only those of radio receivers matter here."""
        self._radio.receive(status, plots)

    def observe(self, signature: Signature) -> dict[ObjectClass, float]:
        """Use one long dwell. Returns what it alone suggests."""
        probabilities = self._signature_model(signature.power_db)
        memory = self._memory.setdefault(signature.track_id, _Memory())
        memory.last_seen = max(memory.last_seen, signature.arrived_at)
        memory.signature = FADE * memory.signature + log_evidence(probabilities)
        memory.dwells = FADE * memory.dwells + 1
        return _labelled(np.append(probabilities, 0.0))

    def classify(self, tracks: Sequence[Track]) -> list[Track]:
        """The same tracks with class probabilities filled in."""
        if self._evidence is Evidence.NONE or not tracks:
            return list(tracks)
        now = tracks[0].time
        self._memory = {i: m for i, m in self._memory.items() if now - m.last_seen <= FORGET_S}
        due = []
        for track in tracks:
            memory = self._memory.setdefault(track.track_id, _Memory())
            memory.last_seen = now
            if not memory.history or now - memory.history[-1].time >= 1.0 - 1e-6:
                memory.history.append(track)
                due.append(memory)
        if due and self._evidence is not Evidence.SIGNATURE:
            opinions = self._motion_model(np.array([motion_features(m.history) for m in due]))
            for memory, opinion in zip(due, opinions, strict=True):
                memory.motion = opinion
        self._radio.update(tracks, [self._memory[t.track_id].drone_chance for t in tracks])
        return [self._judge(track) for track in tracks]

    def _judge(self, track: Track) -> Track:
        memory = self._memory[track.track_id]
        radio = self._radio.log_evidence(track.track_id)
        if memory.motion is None and memory.dwells == 0 and radio == 0:
            return track  # no evidence yet: unknown
        probabilities = pool(memory.motion, memory.signature, memory.dwells, self._pooling, radio)
        memory.drone_chance = float(probabilities[CLASSES.index(ObjectClass.DRONE)])
        return track.model_copy(update={"class_probabilities": _labelled(probabilities)})


def _labelled(probabilities: Array) -> dict[ObjectClass, float]:
    return dict(zip((*CLASSES, ObjectClass.UNKNOWN), probabilities.tolist(), strict=True))
