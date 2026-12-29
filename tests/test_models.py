from pathlib import Path

import numpy as np
import pytest

from cuas.contracts import ObjectClass
from cuas.detect import models
from cuas.detect.features import (
    MOTION_FEATURES,
)
from cuas.detect.models import Forest, _convolve, load_forest, tempered
from cuas.scenario import Radar

RADAR = Radar()
DRONE, BIRD, UNKNOWN = ObjectClass.DRONE, ObjectClass.BIRD, ObjectClass.UNKNOWN
VELOCITY = np.linspace(-78, 80, 128)


def test_forest_follows_its_branches() -> None:
    """One split on the second input: at most 5 is class 0, above is class 2."""
    forest = Forest(
        roots=np.array([0], np.int32),
        feature=np.array([1, -1, -1], np.int32),
        threshold=np.array([5.0, 0, 0]),
        left=np.array([1, -1, -1], np.int32),
        right=np.array([2, -1, -1], np.int32),
        value=np.array([[0.3, 0.3, 0.4], [0.8, 0.1, 0.1], [0.1, 0.1, 0.8]]),
        temperature=1.0,
    )
    result = forest(np.array([[9.0, 5.0], [0.0, 5.1]]))
    assert result == pytest.approx(np.array([[0.8, 0.1, 0.1], [0.1, 0.1, 0.8]]))


def test_forest_rounds_inputs_as_in_training() -> None:
    """An input just above a threshold that rounds down to it goes left, as in scikit-learn."""
    threshold = float(np.float32(0.1))
    forest = Forest(
        roots=np.array([0], np.int32),
        feature=np.array([0, -1, -1], np.int32),
        threshold=np.array([threshold, 0, 0]),
        left=np.array([1, -1, -1], np.int32),
        right=np.array([2, -1, -1], np.int32),
        value=np.array([[0.3, 0.3, 0.4], [0.8, 0.1, 0.1], [0.1, 0.1, 0.8]]),
        temperature=1.0,
    )
    assert forest(np.array([[threshold + 1e-12]])).argmax() == 0
    assert forest(np.array([[threshold + 1e-3]])).argmax() == 2


def test_convolution_matches_a_worked_example() -> None:
    image = np.arange(12.0).reshape(1, 3, 4)
    kernel = np.array([[[[1.0, 0.0], [0.0, 1.0]]]])
    assert _convolve(image, kernel, np.array([1.0]), (1, 2))[0].tolist() == [[6, 10], [14, 18]]


def test_temperature_changes_confidence_but_not_the_answer() -> None:
    before = np.array([0.7, 0.2, 0.1])
    assert tempered(before, 1.0) == pytest.approx(before)
    assert before.max() > tempered(before, 3.0).max() > 1 / 3
    assert tempered(before, 0.5).max() > before.max()


def test_model_refuses_other_features(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    np.savez(tmp_path / "old.npz", features=np.array(["speed"]))
    monkeypatch.setattr(models, "FOLDER", tmp_path)
    with pytest.raises(ValueError, match="trained on different features"):
        load_forest("old", MOTION_FEATURES)
