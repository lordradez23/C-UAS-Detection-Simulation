import numpy as np
import pytest
from hypothesis import given
from hypothesis import strategies as st

from cuas.rng import stream

seeds = st.integers(min_value=0, max_value=2**63 - 1)
names = st.lists(st.text(min_size=1), min_size=1, max_size=4).map(tuple)


@given(seeds, names)
def test_same_seed_and_name_repeat(seed: int, name: tuple[str, ...]) -> None:
    assert np.array_equal(stream(seed, *name).random(8), stream(seed, *name).random(8))


@given(seeds, names, names)
def test_different_names_differ(seed: int, a: tuple[str, ...], b: tuple[str, ...]) -> None:
    if a != b:
        assert not np.array_equal(stream(seed, *a).random(8), stream(seed, *b).random(8))


def test_different_seeds_differ() -> None:
    assert not np.array_equal(stream(1, "a").random(8), stream(2, "a").random(8))


def test_streams_are_uncorrelated() -> None:
    n = 100_000
    r = np.corrcoef(stream(1, "sensor", "a").random(n), stream(1, "sensor", "b").random(n))[0, 1]
    assert abs(r) < 5 / np.sqrt(n)


@pytest.mark.parametrize("name", [(), ("",), ("a", "")])
def test_unnamed_stream_is_rejected(name: tuple[str, ...]) -> None:
    with pytest.raises(ValueError, match="non-empty name"):
        stream(1, *name)
