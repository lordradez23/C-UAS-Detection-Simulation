"""Trained models, stored as plain arrays and run with NumPy alone.

Training uses scikit-learn and PyTorch (``experiments/classifier_training.py``). Running
does not, which keeps installation small and results repeatable. Each file also holds
the names of its inputs, so that a model cannot silently be fed the wrong ones.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view
from numpy.typing import NDArray

from cuas.contracts import ObjectClass
from cuas.geometry import Array

FOLDER = Path(__file__).parent / "trained"
CLASSES = (ObjectClass.DRONE, ObjectClass.BIRD, ObjectClass.AIRCRAFT)  # order of outputs

IntArray = NDArray[np.int32]


def softmax(scores: Array) -> Array:
    shifted = np.exp(scores - scores.max(axis=-1, keepdims=True))
    return np.asarray(shifted / shifted.sum(axis=-1, keepdims=True), dtype=np.float64)


def tempered(probabilities: Array, temperature: float) -> Array:
    """Less certain if ``temperature`` is above 1, more certain below."""
    return softmax(np.log(np.maximum(probabilities, 1e-4)) / temperature)


@dataclass(frozen=True)
class Forest:
    """Average of many decision trees, all stored end to end."""

    roots: IntArray
    feature: IntArray  # -1 at a leaf
    threshold: Array
    left: IntArray
    right: IntArray
    value: Array  # (node, class) probabilities
    temperature: float

    def __call__(self, inputs: Array) -> Array:
        """Class probabilities, shape (n, 3), for inputs of shape (n, features)."""
        # Training rounds inputs to 32 bits before comparing them, so do the same here.
        inputs = inputs.astype(np.float32).astype(np.float64)
        rows = np.arange(len(inputs))[:, None]
        node = np.tile(self.roots, (len(inputs), 1))
        while True:
            feature = self.feature[node]
            inner = feature >= 0
            if not inner.any():
                break
            goes_left = inputs[rows, feature] <= self.threshold[node]
            node = np.where(inner, np.where(goes_left, self.left[node], self.right[node]), node)
        return tempered(self.value[node].mean(axis=1), self.temperature)


def _convolve(image: Array, kernel: Array, bias: Array, stride: tuple[int, int]) -> Array:
    """(channels in, h, w) to (channels out, h', w'), without padding."""
    windows = sliding_window_view(image, kernel.shape[2:], axis=(1, 2))
    windows = windows[:, :: stride[0], :: stride[1]]
    return np.asarray(np.tensordot(kernel, windows, ([1, 2, 3], [0, 3, 4]))) + bias[:, None, None]


def network_input(power_db: Array) -> Array:
    return np.clip(power_db, -5.0, 45.0) / 20.0


@dataclass(frozen=True)
class Network:
    """Three convolutions, then the mean and peak of each channel, then one linear layer."""

    kernels: tuple[Array, ...]
    biases: tuple[Array, ...]
    weight: Array
    offset: Array
    temperature: float

    STRIDES = ((2, 1), (2, 2), (2, 2))

    def __call__(self, power_db: Array) -> Array:
        """Class probabilities for one signature."""
        layer = network_input(power_db)[None]
        for kernel, bias, stride in zip(self.kernels, self.biases, self.STRIDES, strict=True):
            layer = np.maximum(_convolve(layer, kernel, bias, stride), 0)
        summary = np.concatenate([layer.mean(axis=(1, 2)), layer.max(axis=(1, 2))])
        return softmax((self.weight @ summary + self.offset) / self.temperature)


def load_forest(name: str, features: Sequence[str]) -> Forest:
    with np.load(FOLDER / f"{name}.npz") as data:
        if data["features"].tolist() != list(features):
            raise ValueError(f"model '{name}' was trained on different features; train it again")
        return Forest(
            roots=data["roots"],
            feature=data["feature"],
            threshold=data["threshold"].astype(np.float64),
            left=data["left"],
            right=data["right"],
            value=data["value"].astype(np.float64),
            temperature=float(data["temperature"]),
        )


def load_network(name: str) -> Network:
    with np.load(FOLDER / f"{name}.npz") as data:
        layers = range(len(Network.STRIDES))
        return Network(
            kernels=tuple(data[f"kernel{i}"].astype(np.float64) for i in layers),
            biases=tuple(data[f"bias{i}"].astype(np.float64) for i in layers),
            weight=data["weight"].astype(np.float64),
            offset=data["offset"].astype(np.float64),
            temperature=float(data["temperature"]),
        )
