"""Is it fast enough? Batch speed, and a live run with twenty targets.

    uv run python experiments/live_performance.py    # about 2 minutes, on an idle computer

Run it on the computer used for the demonstration: the result belongs to that computer.
The delay is measured by a real client of the console, from the moment a radar detection
arrives at the system to the moment the screen receives a picture that has used it.
"""

import json
import math
import os
import platform
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.request import Request, urlopen

import numpy as np
import yaml
from common import ROOT, write_table
from websockets.sync.client import connect

from cuas.detect.fusion import FusionSettings
from cuas.runner import run
from cuas.scenario import load_scenario

OUT = ROOT / "docs/results/phase-8"
PORT = 8799
TARGETS = 20
LIVE_S = 120
START_UP_S = 5.0  # ignored at the beginning, while the page loads


def batch_speed() -> float:
    """Simulated seconds per second, on one core."""
    scenario = load_scenario(ROOT / "scenarios/s1-single-inbound.yaml")
    with tempfile.TemporaryDirectory() as folder:
        run(scenario.model_copy(update={"duration_s": 5.0}), Path(folder) / "warm-up")
        begun = time.perf_counter()
        run(scenario, Path(folder) / "timed")
        return scenario.duration_s / (time.perf_counter() - begun)


def crowded(folder: Path) -> None:
    """Twenty drones at once, inbound from every direction, all inside radar range."""
    targets = []
    for i in range(TARGETS):
        angle = 2 * math.pi * i / TARGETS
        start = [2800 * math.sin(angle), 2800 * math.cos(angle), 60.0 + 8 * i]
        end = [500 * math.sin(angle), 500 * math.cos(angle), 60.0 + 8 * i]
        targets.append(
            {"id": f"drone-{i:02d}", "platform": "multirotor", "speed_mps": 15}
            | {"waypoints": [start, end], "emitting": i % 2 == 0}
        )
    scenario = yaml.safe_load((ROOT / "scenarios/common/reference-site.yaml").read_text())
    scenario |= {"name": "crowded", "seed": 1, "duration_s": LIVE_S, "targets": targets}
    (folder / "crowded.yaml").write_text(yaml.safe_dump(scenario))


def live() -> tuple[list[float], list[float], float]:
    """Delay of each radar detection, how late the simulation ran, and tracks on screen."""
    with tempfile.TemporaryDirectory() as name:
        folder = Path(name)
        crowded(folder)
        code = "import sys; from cuas.cli import main; sys.exit(main())"
        server = subprocess.Popen(
            [
                sys.executable,
                "-c",
                code,
                "console",
                "--port",
                str(PORT),
                "--scenarios",
                str(folder),
                "--runs",
                str(folder / "runs"),
            ]
        )
        try:
            for _ in range(100):
                try:
                    urlopen(f"http://127.0.0.1:{PORT}/api/scenarios").close()
                    break
                except OSError:
                    time.sleep(0.2)
            request = Request(
                f"http://127.0.0.1:{PORT}/api/session",
                json.dumps({"scenario": "crowded"}).encode(),
                {"Content-Type": "application/json"},
            )
            urlopen(request).close()
            frames = []
            with connect(f"ws://127.0.0.1:{PORT}/api/live", max_size=None) as socket:
                while True:
                    message = json.loads(socket.recv(timeout=30))
                    if message["type"] != "frame":
                        continue
                    frames.append((time.perf_counter(), message))
                    if message["finished"]:
                        break
        finally:
            server.terminate()
            server.wait()
    # The fastest frame shows how simulated and real time correspond.
    offset = min(received - frame["time"] for received, frame in frames)
    buffer = FusionSettings().buffer_s
    arrivals = {
        detection["arrived_at"]
        for _, frame in frames
        for detection in frame["detections"]
        if detection["sensor_kind"] == "radar" and detection["arrived_at"] > START_UP_S
    }
    delays = []
    for arrival in sorted(arrivals):
        shown = [r for r, frame in frames if frame["time"] >= arrival + buffer]
        if shown:
            delays.append(shown[0] - (offset + arrival))
    late = [frame["late_s"] for _, frame in frames if frame["time"] > START_UP_S]
    tracks = np.mean([len(frame["tracks"]) for _, frame in frames if frame["time"] > 30])
    return delays, late, float(tracks)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    speed = batch_speed()
    delays, late, tracks = live()
    computer = f"{platform.machine()}, {os.cpu_count()} processor threads"
    rows: list[list[object]] = [
        ["batch speed, one core (times real time)", f"{speed:.1f}", "at least 10", computer],
        ["live: mean tracks on screen, 20 drones", f"{tracks:.1f}", "", computer],
        ["live: most the simulation ran late (s)", f"{max(late):.3f}", "0 is real time", computer],
        [
            "live: detection to screen, 95th percentile (s)",
            f"{np.percentile(delays, 95):.3f}",
            "at most 0.500",
            computer,
        ],
        ["live: detection to screen, median (s)", f"{np.median(delays):.3f}", "", computer],
    ]
    write_table(OUT / "performance.csv", ["measure", "value", "required", "computer"], rows)
    for row in rows:
        print(*row[:3], sep=" | ")


if __name__ == "__main__":
    main()
