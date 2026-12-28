"""Independent, named random streams derived from one master seed (SRS section 3.3).

A stream depends only on the master seed and its own name, never on how many
other streams exist or the order they were created in. Removing a sensor
therefore leaves every other sensor's noise unchanged, which is what makes
paired comparison between configurations valid.
"""

import hashlib

import numpy as np


def stream(seed: int, *name: str) -> np.random.Generator:
    """Return the generator for a named random process, starting from its beginning."""
    if not name or not all(name):
        raise ValueError("a random stream needs a non-empty name")
    # Length prefixes keep ("a", "bc") distinct from ("ab", "c").
    label = b"".join(len(p.encode()).to_bytes(4, "big") + p.encode() for p in name)
    digest = hashlib.sha256(label).digest()
    key = tuple(int.from_bytes(digest[i : i + 4], "big") for i in range(0, 32, 4))
    return np.random.Generator(np.random.PCG64(np.random.SeedSequence(seed, spawn_key=key)))
