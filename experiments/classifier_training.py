"""Trains the classifiers and stores them in src/cuas/detect/trained.

    uv run --group train python experiments/classifier_training.py         # about 25 minutes
    uv run --group train python experiments/classifier_training.py motion  # one step only

Seeds decide everything, so training, validation and test objects never mix (SRS-CLS-04):

* training runs and dwells fit the models;
* validation runs and dwells set temperatures and the weight of each kind of evidence;
* test seeds are used only by ``classification.py``, never here.
"""

import argparse
import json
import math
import tempfile
from collections import Counter, defaultdict, deque
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import torch
from classifier_examples import SITE, example_dwell
from numpy.typing import NDArray
from scipy.optimize import minimize, minimize_scalar
from sklearn.ensemble import RandomForestClassifier

from cuas.contracts import Track
from cuas.detect.classifier import FADE, HISTORY, Evidence, Pooling, log_evidence, pool
from cuas.detect.features import (
    MOTION_FEATURES,
    SIGNATURE_FEATURES,
    motion_features,
    signature_features,
)
from cuas.detect.fusion import FusionSettings
from cuas.detect.models import (
    CLASSES,
    FOLDER,
    Network,
    load_forest,
    load_network,
    network_input,
    tempered,
)
from cuas.evaluate.identity import identify
from cuas.eventlog import read_events
from cuas.geometry import Array
from cuas.population import random_traffic
from cuas.runner import EVENTS_FILE, run

TRAINING_RUNS = range(10_000, 10_720)
VALIDATION_RUNS = range(20_000, 20_080)
TRAINING_DWELLS = range(100_000, 124_000)
VALIDATION_DWELLS = range(200_000, 204_000)

Labels = NDArray[np.int64]
Examples = tuple[Array, Labels, Array]  # inputs, class indices, weights
Dwells = list[tuple[Array, Array, Labels]]  # velocities, signatures, class indices


Row = tuple[int, str, Array, Array, float]


def run_tracks(job: tuple[int, Evidence]) -> list[Row]:
    """Per track sample: class index, object, motion features, summed dwell evidence, dwells."""
    seed, evidence = job
    with tempfile.TemporaryDirectory() as folder:
        run(random_traffic(SITE, seed), Path(folder), FusionSettings(), evidence)
        events = Path(folder) / EVENTS_FILE
        samples = identify(events)
        dwells = [e for e in read_events(events) if e["type"] == "signature"]
        tracks = [Track.model_validate(e) for e in read_events(events) if e["type"] == "track"]
    known = {(s.track.track_id, s.track.time): s for s in samples}
    evidence_sum: dict[int, Array] = defaultdict(lambda: np.zeros(len(CLASSES)))
    count: dict[int, float] = defaultdict(float)
    history: dict[int, deque[Track]] = defaultdict(lambda: deque(maxlen=HISTORY))
    rows = []
    for track in tracks:
        while dwells and dwells[0]["arrived_at"] <= track.time:
            dwell = dwells.pop(0)
            opinion = np.array([dwell["class_probabilities"][c] for c in CLASSES])
            i = dwell["track_id"]
            evidence_sum[i] = FADE * evidence_sum[i] + log_evidence(opinion)
            count[i] = FADE * count[i] + 1
        history[track.track_id].append(track)
        sample = known.get((track.track_id, track.time))
        if sample is not None:
            rows.append(
                (
                    CLASSES.index(sample.object_class),
                    f"{seed}/{sample.target_id}",
                    motion_features(history[track.track_id]),
                    evidence_sum[track.track_id].copy(),
                    count[track.track_id],
                )
            )
    return rows


def balance(labels: Labels, objects: list[str]) -> Array:
    """Weights that make classes count equally, and objects within a class too."""
    count = Counter(objects)
    weights = np.array([1 / count[name] for name in objects])
    for label in np.unique(labels):
        weights[labels == label] /= weights[labels == label].sum()
    return np.asarray(weights / weights.mean(), dtype=np.float64)


def log_loss(probabilities: Array, labels: Labels, weights: Array) -> float:
    chosen = probabilities[np.arange(len(labels)), labels]
    return float(np.average(-np.log(np.maximum(chosen, 1e-12)), weights=weights))


def best_temperature(probabilities: Array, labels: Labels, weights: Array) -> float:
    found = minimize_scalar(
        lambda t: log_loss(tempered(probabilities, t), labels, weights),
        bounds=(0.2, 5.0),
        method="bounded",
    )
    return float(found.x)


def store_forest(
    name: str, forest: RandomForestClassifier, features: tuple[str, ...], temperature: float
) -> None:
    trees = [e.tree_ for e in forest.estimators_]
    starts = np.cumsum([0] + [t.node_count for t in trees[:-1]])
    np.savez_compressed(
        FOLDER / f"{name}.npz",
        roots=starts.astype(np.int32),
        feature=np.concatenate([np.maximum(t.feature, -1) for t in trees]).astype(np.int32),
        threshold=np.concatenate([t.threshold for t in trees]).astype(np.float64),
        left=np.concatenate(
            [t.children_left + s for t, s in zip(trees, starts, strict=True)]
        ).astype(np.int32),
        right=np.concatenate(
            [t.children_right + s for t, s in zip(trees, starts, strict=True)]
        ).astype(np.int32),
        value=np.concatenate([t.value[:, 0] for t in trees]).astype(np.float32),
        temperature=temperature,
        features=np.array(features),
    )


def train_forest(
    name: str,
    features: tuple[str, ...],
    training: Examples,
    validation: Examples,
) -> None:
    inputs, labels, weights = training
    forest = RandomForestClassifier(
        n_estimators=100, max_depth=10, min_samples_leaf=20, random_state=1, n_jobs=-1
    )
    forest.fit(inputs, labels, sample_weight=weights)
    store_forest(name, forest, features, 1.0)
    inputs, labels, weights = validation
    stored = load_forest(name, features)(inputs)
    # Adding up 32-bit leaf values may differ in the last digits.
    if not np.allclose(stored, forest.predict_proba(inputs), atol=1e-3):
        raise RuntimeError(f"stored {name} model disagrees with the trained one")
    temperature = best_temperature(stored, labels, weights)
    store_forest(name, forest, features, temperature)
    accuracy = np.average(stored.argmax(axis=1) == labels, weights=weights)
    print(f"{name}: validation accuracy {accuracy:.3f}, temperature {temperature:.2f}")


def train_network(
    training: tuple[Array, Labels], validation: tuple[Array, Labels], epochs: int = 25
) -> None:
    torch.manual_seed(1)
    torch.use_deterministic_algorithms(True)
    channels = (1, 12, 24, 32)
    sizes = ((7, 3), (5, 3), (5, 3))
    layers: list[torch.nn.Module] = []
    for i, (size, stride) in enumerate(zip(sizes, Network.STRIDES, strict=True)):
        layers += [torch.nn.Conv2d(channels[i], channels[i + 1], size, stride), torch.nn.ReLU()]
    body = torch.nn.Sequential(*layers)
    head = torch.nn.Linear(2 * channels[-1], len(CLASSES))
    drop = torch.nn.Dropout(0.3)

    def forward(images: torch.Tensor) -> torch.Tensor:
        maps = body(images)
        return head(drop(torch.cat([maps.mean(dim=(2, 3)), maps.amax(dim=(2, 3))], dim=1)))

    images, labels = (torch.tensor(a) for a in (network_input(training[0]), training[1]))
    images = images.float()[:, None]
    held, held_labels = torch.tensor(network_input(validation[0])).float()[:, None], validation[1]
    parameters = [*body.parameters(), *head.parameters()]
    optimiser = torch.optim.AdamW(parameters, lr=2e-3, weight_decay=1e-3)
    batches = math.ceil(len(images) / 128)
    schedule = torch.optim.lr_scheduler.OneCycleLR(optimiser, 4e-3, total_steps=epochs * batches)
    best, scores = math.inf, np.zeros((0, 3))
    kept: dict[str, Array] = {}
    for epoch in range(epochs):
        drop.train()
        for batch in torch.randperm(len(images)).split(128):
            optimiser.zero_grad()
            loss = torch.nn.functional.cross_entropy(forward(images[batch]), labels[batch])
            loss.backward()
            optimiser.step()
            schedule.step()
        drop.eval()
        with torch.no_grad():
            logits = forward(held).double().numpy()
        shifted = np.exp(logits - logits.max(axis=1, keepdims=True))
        probabilities = shifted / shifted.sum(axis=1, keepdims=True)
        loss_now = log_loss(probabilities, held_labels, np.ones(len(held_labels)))
        if loss_now < best:
            best, scores = loss_now, probabilities
            convolutions = [layer for layer in body if isinstance(layer, torch.nn.Conv2d)]
            kept = {
                f"{name}{i}": tensor.detach().numpy().copy()
                for i, c in enumerate(convolutions)
                for name, tensor in (("kernel", c.weight), ("bias", c.bias))
            }
            kept |= {
                "weight": head.weight.detach().numpy().copy(),
                "offset": head.bias.detach().numpy().copy(),
            }
        accuracy = np.mean(probabilities.argmax(axis=1) == held_labels)
        print(
            f"network epoch {epoch + 1}: loss {loss_now:.3f}, accuracy {accuracy:.3f}", flush=True
        )
    temperature = best_temperature(scores, held_labels, np.ones(len(held_labels)))
    np.savez_compressed(
        FOLDER / "signature-network.npz", allow_pickle=False, temperature=1.0, **kept
    )
    stored = np.array([load_network("signature-network")(p) for p in validation[0][:100]])
    if not np.allclose(stored, scores[:100], atol=1e-3):
        raise RuntimeError("stored network disagrees with the trained one")
    np.savez_compressed(
        FOLDER / "signature-network.npz", allow_pickle=False, temperature=temperature, **kept
    )


def store_pooling(fitted: dict[Evidence, Pooling]) -> None:
    text = json.dumps({evidence: vars(weights) for evidence, weights in fitted.items()}, indent=2)
    (FOLDER / "pooling.json").write_text(text + "\n", encoding="utf-8")


def fit_pooling(rows: list[Row]) -> None:
    """Fitted separately for each choice of evidence, so that none is put at a disadvantage."""
    labels = np.array([r[0] for r in rows])
    weights = balance(labels, [r[1] for r in rows])
    motion = load_forest("motion", MOTION_FEATURES)(np.array([r[2] for r in rows]))
    signature = [(r[3], r[4]) for r in rows]
    fitted = {}
    for evidence in (Evidence.MOTION, Evidence.SIGNATURE, Evidence.BOTH):
        motion_used = float(evidence is not Evidence.SIGNATURE)
        dwells_used = float(evidence is not Evidence.MOTION)
        use = np.array([motion_used, dwells_used, dwells_used])

        def loss(w: Array, use: Array = use) -> float:
            trust = Pooling(*(np.exp(w) * use))
            pooled = np.array(
                [pool(m, s, n, trust) for m, (s, n) in zip(motion, signature, strict=True)]
            )
            return log_loss(pooled, labels, weights)

        start = np.log([1.0, 0.7, 0.5])
        found = minimize(loss, start, method="Nelder-Mead", options={"maxiter": 80})
        fitted[evidence] = Pooling(*(round(float(w), 3) for w in np.exp(found.x) * use))
        print(f"{evidence}: {fitted[evidence]}, validation loss {found.fun:.3f}", flush=True)
    store_pooling(fitted)


def train_signature_features(images: Dwells, executor: ProcessPoolExecutor) -> None:
    described = []
    for axis, power, labels in images:
        jobs = executor.map(signature_features, [axis] * len(power), power, chunksize=500)
        described.append((np.array(list(jobs)), labels, np.ones(len(labels))))
    train_forest("signature-features", SIGNATURE_FEATURES, *described)


def make_dwells(executor: ProcessPoolExecutor) -> Dwells:
    found = []
    for seeds in (TRAINING_DWELLS, VALIDATION_DWELLS):
        examples = list(executor.map(example_dwell, seeds, chunksize=100))
        power, labels = np.array([e[1] for e in examples]), np.array([e[2] for e in examples])
        found.append((examples[0][0], power, labels))
    return found


def train_motion(executor: ProcessPoolExecutor) -> None:
    moved = []
    for seeds in (TRAINING_RUNS, VALIDATION_RUNS):
        jobs = [(seed, Evidence.NONE) for seed in seeds]
        rows = [row for rows in executor.map(run_tracks, jobs) for row in rows]
        labels = np.array([r[0] for r in rows])
        weights = balance(labels, [r[1] for r in rows])
        moved.append((np.array([r[2] for r in rows]), labels, weights))
    train_forest("motion", MOTION_FEATURES, *moved)


def train_pooling(executor: ProcessPoolExecutor) -> None:
    """With the models in place, see how their evidence adds up over real tracks."""
    even = Pooling(motion=1.0, signature=1.0, repeat=1.0)
    store_pooling({evidence: even for evidence in Evidence})  # does not affect the recordings
    jobs = [(seed, Evidence.BOTH) for seed in VALIDATION_RUNS]
    fit_pooling([row for rows in executor.map(run_tracks, jobs) for row in rows])


STEPS = ("features", "network", "motion", "pooling")


def main() -> None:
    parser = argparse.ArgumentParser(description="Train the classifiers")
    parser.add_argument("steps", nargs="*", metavar="STEP", help=f"any of {', '.join(STEPS)}")
    steps = parser.parse_args().steps or STEPS
    if unknown := set(steps) - set(STEPS):
        parser.error(f"unknown step: {', '.join(sorted(unknown))}")
    FOLDER.mkdir(exist_ok=True)
    with ProcessPoolExecutor() as executor:
        dwells = make_dwells(executor) if {"features", "network"} & set(steps) else []
        if "features" in steps:
            train_signature_features(dwells, executor)
        if "motion" in steps:
            train_motion(executor)
        if "pooling" in steps:
            train_pooling(executor)
    if "network" in steps:
        (_, power, labels), (_, held_power, held_labels) = dwells
        train_network((power, labels), (held_power, held_labels))


if __name__ == "__main__":
    main()
