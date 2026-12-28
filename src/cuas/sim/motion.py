"""Where every simulated object really is."""

import math
from itertools import pairwise

from cuas.contracts import ObjectClass
from cuas.scenario import SPEED_LIMITS, Platform, Scenario, Target
from cuas.sim.truth import TruthState

OBJECT_CLASS = {
    Platform.MULTIROTOR: ObjectClass.DRONE,
    Platform.FPV: ObjectClass.DRONE,
    Platform.FIXED_WING: ObjectClass.DRONE,
    Platform.BIRD: ObjectClass.BIRD,
    Platform.AIRCRAFT: ObjectClass.AIRCRAFT,
}


def truth_at(target: Target, time: float) -> TruthState | None:
    """State of a target flying its waypoints at constant speed, or None if absent.

    Turns are instantaneous. At the last waypoint a platform that can hover stays
    there; one that cannot leaves the simulation. Position is computed directly
    from the time, so there is no integration error.
    """
    elapsed = time - target.start_s
    if elapsed < 0:
        return None

    remaining = elapsed * target.speed_mps
    position, velocity = target.waypoints[-1], (0.0, 0.0, 0.0)
    for start, end in pairwise(target.waypoints):
        length = math.dist(start, end)
        if remaining < length:
            ux, uy, uz = ((b - a) / length for a, b in zip(start, end, strict=True))
            position = (
                start[0] + ux * remaining,
                start[1] + uy * remaining,
                start[2] + uz * remaining,
            )
            velocity = (ux * target.speed_mps, uy * target.speed_mps, uz * target.speed_mps)
            break
        remaining -= length
    else:
        if SPEED_LIMITS[target.platform][0] > 0:
            return None

    return TruthState(
        target_id=target.id,
        time=time,
        object_class=OBJECT_CLASS[target.platform],
        state=(*position, *velocity),
        emitting=target.emitting,
        authorised=target.authorised,
    )


def world_at(scenario: Scenario, time: float) -> list[TruthState]:
    states = (truth_at(target, time) for target in scenario.targets)
    return [state for state in states if state is not None]
