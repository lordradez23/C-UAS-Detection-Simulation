"""The detection domain must not be able to see ground truth."""

import subprocess
import sys
from pathlib import Path

import pytest

from cuas import contracts

ROOT = Path(__file__).parent.parent


def lint_imports() -> subprocess.CompletedProcess[str]:
    code = "from importlinter.cli import lint_imports_command as c; c()"
    return subprocess.run(
        [sys.executable, "-c", code, "--no-cache"], cwd=ROOT, capture_output=True, text=True
    )


@pytest.mark.req("SRS-NFR-02")
def test_domain_boundaries_hold() -> None:
    result = lint_imports()
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.req("SRS-NFR-02")
def test_shared_messages_do_not_expose_truth() -> None:
    assert not [name for name in dir(contracts) if "truth" in name.lower()]
