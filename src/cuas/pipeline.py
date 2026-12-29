"""The complete system, moved forward one time step at a time.

Batch runs and the live demonstration both use this, so what is shown is what is
measured. Whatever happens is passed to ``record`` in order; the caller decides whether
to store it, send it to a screen, or both.
"""

import hashlib
from collections.abc import Callable, Sequence
from dataclasses import asdict
from typing import Any, Protocol

from pydantic import BaseModel
from threadpoolctl import threadpool_limits

from cuas.contracts import (
    SCHEMA_VERSION,
    Alert,
    Assessment,
    Plot,
    SensorSite,
    SensorStatus,
    Signature,
    SignatureReport,
    Track,
)
from cuas.detect.alerts import AlertManager, AlertSettings
from cuas.detect.authorisation import Assessor, ThreatSettings
from cuas.detect.classifier import Classifier, Evidence
from cuas.detect.cueing import DwellPlanner, choose_cues
from cuas.detect.fusion import FusionSettings, FusionTracker, RfSilence
from cuas.detect.tracker import NearestNeighbourTracker, TrackerSettings
from cuas.scenario import Fault, Scenario, Weather
from cuas.sim.simulator import Simulator

CUE_PERIOD_S = 0.5
DWELL_PERIOD_S = 1.0
DECISION_PERIOD_S = 1.0

Settings = FusionSettings | TrackerSettings  # the type chooses the tracker
Record = Callable[[BaseModel | dict[str, Any]], None]


class Tracker(Protocol):
    def receive(self, status: SensorStatus, plots: Sequence[Plot]) -> None: ...
    def advance(self, now: float) -> None: ...
    def tracks_at(self, time: float) -> list[Track]: ...


def _make_tracker(scenario: Scenario, sites: list[SensorSite], settings: Settings) -> Tracker:
    if isinstance(settings, FusionSettings):
        return FusionTracker(sites, settings, scenario.terrain)
    return NearestNeighbourTracker(sites, settings)


class Pipeline:
    """Call ``step`` until ``finished``. The operator's actions may come in between."""

    def __init__(
        self,
        scenario: Scenario,
        record: Record,
        settings: Settings | None = None,
        evidence: Evidence = Evidence.ALL,
    ) -> None:
        # The matrix library rounds differently with another number of threads, which would
        # make a recording depend on the computer. For matrices this small one is also faster.
        threadpool_limits(limits=1)
        self.scenario = scenario
        self.signatures: list[Signature] = []  # in the order of the records about them
        self.tracks: list[Track] = []  # as last sampled
        self.assessments: list[Assessment] = []  # as last decided
        self._record = record
        settings = settings or FusionSettings()
        self.sites = [
            SensorSite(
                sensor_id=s.id,
                sensor_kind=s.kind,
                position=s.position,
                coverage_m=s.coverage_m,
                period_s=s.period_s,
            )
            for s in scenario.sensors
        ]
        zones = scenario.site.zones
        self._zones = zones
        self._simulator = Simulator(scenario)
        self._tracker = _make_tracker(scenario, self.sites, settings)
        self._classifier = Classifier(evidence, self.sites)
        self._planner = DwellPlanner(self.sites, zones)
        self._assessor = Assessor(self.sites, zones, scenario.approved_flights)
        self._alerts = AlertManager()
        self._step = 0
        self._lost: tuple[str, ...] = ()
        record(
            {
                "type": "header",
                "schema_version": SCHEMA_VERSION,
                "scenario": scenario.model_dump(mode="json"),
                "tracker": {"type": type(settings).__name__, **asdict(settings)},
                "classifier": {"evidence": evidence},
                "threat": asdict(ThreatSettings()),
                "alerts": asdict(AlertSettings()),
            }
        )

    @property
    def finished(self) -> bool:
        return self._step > self._simulator.steps

    @property
    def time(self) -> float:
        return max(self._simulator.time, 0.0)

    def _due(self, period_s: float) -> bool:
        return self._step % max(1, round(period_s / self.scenario.step_s)) == 0

    def step(self) -> None:
        """Deliver the reports that have arrived; sample truth and tracks at regular times.

        A sample at time t uses only reports that had arrived by t, so tracking error
        includes the effect of sensor delay.
        """
        if self.finished:
            raise RuntimeError("the scenario has ended")
        simulator, record = self._simulator, self._record
        for report in simulator.advance():
            record(report.status)
            for plot in report.plots:
                record(plot)
            for identity in report.identities:
                record(identity)
            self._tracker.receive(report.status, report.plots)
            self._classifier.hear(report.status, report.plots)
            self._assessor.receive(report.status, report.identities)
        now = simulator.time
        self._tracker.advance(now)
        self._take_signatures()

        sampling, deciding = self._due(self.scenario.report_period_s), self._due(DECISION_PERIOD_S)
        cueing, dwelling = self._due(CUE_PERIOD_S), self._due(DWELL_PERIOD_S)
        tracks: list[Track] = []
        if sampling or deciding or cueing or dwelling:
            tracks = self._classifier.classify(self._tracker.tracks_at(now))
            self.tracks = tracks
        if self._classifier.wants_signatures and dwelling:
            simulator.dwell(self._planner.requests(tracks))
        if cueing:
            for cue in choose_cues(self.sites, self._zones, tracks):
                simulator.cue(cue)
                record(cue)
        if deciding:
            self._decide(tracks, now)
        if sampling:
            self._sample(tracks, now)
        self._step += 1

    def _take_signatures(self) -> None:
        for signature in self._simulator.signatures():
            opinion = self._classifier.observe(signature)
            self._planner.done(signature.track_id, signature.measured_at)
            self.signatures.append(signature)
            self._record(
                SignatureReport(
                    sensor_id=signature.sensor_id,
                    track_id=signature.track_id,
                    measured_at=signature.measured_at,
                    arrived_at=signature.arrived_at,
                    sha256=hashlib.sha256(signature.power_db.tobytes()).hexdigest(),
                    class_probabilities=opinion,
                )
            )

    def _decide(self, tracks: Sequence[Track], now: float) -> None:
        self.assessments = self._assessor.assess(tracks)
        for assessment in self.assessments:
            self._record(assessment)
        for alert in self._alerts.update(self.assessments, now):
            self._record(alert)
        self._assessor.forget(self._alerts.known)

    def _sample(self, tracks: Sequence[Track], now: float) -> None:
        self._record({"type": "sample", "time": now})
        for truth in self._simulator.world.truth(now):
            self._record(truth)
        for track in tracks:
            self._record(track)
        if isinstance(self._tracker, FusionTracker):
            coverage = self._tracker.coverage_at(now)
            if coverage.lost != self._lost:
                self._lost = coverage.lost
                self._record(coverage)

    def positions(self) -> list[Track]:
        """Tracks at this very moment, for display. Not recorded, and changes nothing.

        Classes are those last judged, up to half a second ago.
        """
        known = {track.track_id: track.class_probabilities for track in self.tracks}
        return [
            track.model_copy(
                update={"class_probabilities": known.get(track.track_id, track.class_probabilities)}
            )
            for track in self._tracker.tracks_at(self.time)
        ]

    # What the operator, or an examiner, may do during a live run. Each action is
    # recorded, so a recording explains any sudden change in it.

    def acknowledge(self, alert_id: int) -> Alert:
        alert = self._alerts.acknowledge(alert_id, self.time)
        self._record(alert)
        return alert

    def inject(self, fault: Fault) -> None:
        self._simulator.inject(fault)
        self._note("fault", fault.model_dump(mode="json"))

    def repair(self, sensor_id: str) -> None:
        self._simulator.repair(sensor_id)
        self._note("repair", {"sensor": sensor_id})

    def set_weather(self, weather: Weather) -> None:
        self._simulator.world.weather = weather
        self._note("weather", weather.model_dump(mode="json"))

    def set_rf_silence(self, meaning: RfSilence) -> None:
        if not isinstance(self._tracker, FusionTracker):
            raise ValueError("the radar-only tracker does not use RF")
        self._tracker.set_rf_silence(meaning)
        self._note("rf_silence", {"meaning": meaning})

    def _note(self, action: str, detail: dict[str, Any]) -> None:
        self._record({"type": "action", "time": self.time, "action": action, "detail": detail})
