"""Ground truth. Only the simulation and evaluation domains may import this module."""

from typing import Literal

from cuas.contracts import Message, ObjectClass, Time


class TruthState(Message):
    """Actual state of one simulated object."""

    type: Literal["truth"] = "truth"
    target_id: str
    time: Time
    object_class: ObjectClass
    state: tuple[float, float, float, float, float, float]
    emitting: bool
    authorised: bool  # holds an approval that covers this place and time
