"""Everything that flies, and where it really is.

Every position is a direct function of time, so there is no integration error and
any moment can be asked for, including the past (sound arrives late).
"""

import math
from bisect import bisect_right
from collections.abc import Callable
from dataclasses import dataclass
from itertools import accumulate, pairwise

import numpy as np

from cuas.airspace import ApprovedFlight
from cuas.contracts import ObjectClass, Vector3
from cuas.flightpath import flown_path
from cuas.rng import stream
from cuas.scenario import (
    DEFAULT_EIRP_DBM,
    DEFAULT_RCS,
    DEFAULT_SIZE_M,
    DEFAULT_SOUND_DB,
    SPEED_LIMITS,
    BirdStyle,
    Broadcast,
    Flock,
    Platform,
    Scenario,
    Target,
)
from cuas.sim.shapes import Shape, random_shape
from cuas.sim.truth import TruthState
from cuas.terrain import Terrain, is_blocked

State = tuple[float, float, float, float, float, float]

OBJECT_CLASS = {
    Platform.MULTIROTOR: ObjectClass.DRONE,
    Platform.FPV: ObjectClass.DRONE,
    Platform.FIXED_WING: ObjectClass.DRONE,
    Platform.BIRD: ObjectClass.BIRD,
    Platform.AIRCRAFT: ObjectClass.AIRCRAFT,
}


@dataclass(frozen=True)
class WorldObject:
    id: str
    platform: Platform
    state_at: Callable[[float], State | None]
    emitting_at: Callable[[float], bool]
    rcs_m2: float
    eirp_dbm: float
    sound_db: float
    size_m: float
    shape: Shape
    flapping: bool = False
    broadcast: Broadcast | None = None
    approval: ApprovedFlight | None = None

    def authorised(self, position: Vector3, time: float) -> bool:
        """Holds an approval that covers being here now."""
        return self.approval is not None and self.approval.covers(position, time)


class Flight:
    """A target flying its path at constant speed.

    Turns at waypoints are instantaneous. At the end a platform that can hover stays
    there; one that cannot leaves the simulation.
    """

    def __init__(self, target: Target, terrain: Terrain) -> None:
        self._target = target
        self._path = flown_path(target.waypoints, target.manoeuvre, target.speed_mps, terrain)
        lengths = (math.dist(a, b) for a, b in pairwise(self._path))
        self._reached = [0.0, *accumulate(lengths)]  # distance flown at each point

    def __call__(self, time: float) -> State | None:
        """State at a moment, or None if absent."""
        elapsed = time - self._target.start_s
        if elapsed < 0:
            return None
        v = self._target.speed_mps
        flown = elapsed * v
        leg = bisect_right(self._reached, flown)
        if leg < len(self._path):
            start, end = self._path[leg - 1], self._path[leg]
            length, done = math.dist(start, end), flown - self._reached[leg - 1]
            ux, uy, uz = ((b - a) / length for a, b in zip(start, end, strict=True))
            return (
                start[0] + ux * done,
                start[1] + uy * done,
                start[2] + uz * done,
                ux * v,
                uy * v,
                uz * v,
            )
        if SPEED_LIMITS[self._target.platform][0] > 0:
            return None
        return (*self._path[-1], 0.0, 0.0, 0.0)


def _from_target(target: Target, scenario: Scenario) -> WorldObject:
    p = target.platform
    approvals = {flight.id: flight for flight in scenario.approved_flights}

    def emitting_at(time: float) -> bool:
        return target.emitting ^ (bisect_right(target.emission_switches_s, time) % 2 == 1)

    return WorldObject(
        id=target.id,
        platform=p,
        state_at=Flight(target, scenario.terrain),
        emitting_at=emitting_at,
        rcs_m2=target.mean_rcs_m2,
        eirp_dbm=DEFAULT_EIRP_DBM[p],
        sound_db=DEFAULT_SOUND_DB[p],
        size_m=DEFAULT_SIZE_M[p],
        shape=random_shape(p, stream(scenario.seed, "shape", target.id)),
        flapping=p is Platform.BIRD,
        broadcast=target.broadcast,
        approval=approvals[target.approval] if target.approval else None,
    )


def _bird(flock: Flock, index: int, seed: int) -> WorldObject:
    """One bird: the flock's shared circle, a fixed place in the group, and its own wander."""
    name = f"{flock.id}-{index:03d}"
    rng = stream(seed, "flock", name)
    turn = float(stream(seed, "flock", flock.id).uniform(0, 2 * math.pi))
    rate = flock.speed_mps / flock.radius_m
    place = np.clip(rng.normal(0, flock.spread_m / 2, 3), -flock.spread_m, flock.spread_m)
    # Two slow waves on each axis. Together they add at most 1.6 m/s to the speed.
    speeds = rng.uniform(0.1, 0.45, (3, 2))
    rates = rng.uniform(0.15, 0.6, (3, 2))
    phases = rng.uniform(0, 2 * math.pi, (3, 2))
    centre = np.array(flock.centre) + place
    flapping = flock.style is BirdStyle.FLAPPING

    def state_at(time: float) -> State:
        angle = turn + rate * time
        waves = rates * time + phases
        x, y, z = (speeds / rates * np.sin(waves)).sum(axis=1).tolist()
        vx, vy, vz = (speeds * np.cos(waves)).sum(axis=1).tolist()
        return (
            float(centre[0]) + flock.radius_m * math.cos(angle) + x,
            float(centre[1]) + flock.radius_m * math.sin(angle) + y,
            max(float(centre[2]) + z, 1.0),
            -flock.speed_mps * math.sin(angle) + vx,
            flock.speed_mps * math.cos(angle) + vy,
            vz,
        )

    return WorldObject(
        id=name,
        platform=Platform.BIRD,
        state_at=state_at,
        emitting_at=lambda time: False,
        rcs_m2=DEFAULT_RCS[Platform.BIRD],
        eirp_dbm=DEFAULT_EIRP_DBM[Platform.BIRD],
        sound_db=DEFAULT_SOUND_DB[Platform.BIRD],
        size_m=DEFAULT_SIZE_M[Platform.BIRD],
        shape=random_shape(Platform.BIRD, stream(seed, "shape", name), flapping=flapping),
        flapping=flapping,
    )


class World:
    def __init__(self, scenario: Scenario) -> None:
        self.terrain = scenario.terrain
        self.weather = scenario.weather
        self.objects = tuple(_from_target(target, scenario) for target in scenario.targets) + tuple(
            _bird(flock, i, scenario.seed) for flock in scenario.flocks for i in range(flock.count)
        )

    def present(self, time: float) -> list[tuple[WorldObject, State]]:
        states = ((thing, thing.state_at(time)) for thing in self.objects)
        return [(thing, state) for thing, state in states if state is not None]

    def truth(self, time: float) -> list[TruthState]:
        return [
            TruthState(
                target_id=thing.id,
                time=time,
                object_class=OBJECT_CLASS[thing.platform],
                state=state,
                emitting=thing.emitting_at(time),
                authorised=thing.authorised(state[:3], time),
            )
            for thing, state in self.present(time)
        ]

    def hidden(self, sensor: Vector3, state: State) -> bool:
        """Whether terrain or a building blocks a sensor's view of an object."""
        return is_blocked(self.terrain, sensor, state[:3])
