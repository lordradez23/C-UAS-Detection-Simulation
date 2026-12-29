"""Requirements about the whole system: speed, reproduction and working offline."""

import csv
import re
import subprocess
import sys
from pathlib import Path

import pytest

from cuas.batch import run_experiment

ROOT = Path(__file__).parent.parent
PAGE = ROOT / "src/cuas/console/static"
TIMED = """
import sys, tempfile, time
from pathlib import Path
from cuas.runner import run
from cuas.scenario import load_scenario

scenario = load_scenario(Path(sys.argv[1]))
with tempfile.TemporaryDirectory() as folder:
    run(scenario.model_copy(update={"duration_s": 5.0}), Path(folder) / "warm-up")
    begun = time.process_time()
    run(scenario, Path(folder) / "timed")
    print(scenario.duration_s / (time.process_time() - begun))
"""


@pytest.mark.req("SRS-NFR-03")
def test_batch_runs_are_ten_times_faster_than_real_time() -> None:
    # In a process of its own, because measuring coverage here would halve the speed.
    timed = subprocess.run(
        [sys.executable, "-c", TIMED, str(ROOT / "scenarios/s1-single-inbound.yaml")],
        capture_output=True,
        text=True,
        check=True,
    )
    assert float(timed.stdout) >= 10


@pytest.mark.req("SRS-NFR-09")
def test_the_published_reference_numbers_are_reproduced(tmp_path: Path) -> None:
    run_experiment(ROOT / "experiments/reference.yaml", ROOT / "scenarios", tmp_path, 1)
    keys = ("scenario", "variation", "configuration", "seed")

    def table(folder: Path) -> dict[tuple[str, ...], dict[str, str]]:
        with (folder / "runs.csv").open(encoding="utf-8") as file:
            return {tuple(row.pop(key) for key in keys): row for row in csv.DictReader(file)}

    published, found = table(ROOT / "docs/results/reference"), table(tmp_path)
    assert len(found) == 4
    for case, row in found.items():
        row.pop("sha256")  # the last digits of a number may differ on another processor
        for name, value in row.items():
            expected = published[case][name]
            if expected == "":
                assert value == "", (case, name)
            else:
                assert float(value) == pytest.approx(float(expected), rel=1e-6), (case, name)


@pytest.mark.req("SRS-NFR-06")
def test_the_console_page_needs_nothing_from_the_internet() -> None:
    page = (PAGE / "index.html").read_text(encoding="utf-8")
    styles = "".join(path.read_text(encoding="utf-8") for path in PAGE.glob("assets/*.css"))
    loaded = re.findall(r'(?:src|href)="([^"]+)"', page) + re.findall(r"url\(([^)]+)\)", styles)
    assert len(loaded) >= 4
    for address in loaded:
        assert not re.match(r"(https?:)?//", address), address
        if not address.startswith("data:"):
            assert (PAGE / address.lstrip("/")).is_file(), address
