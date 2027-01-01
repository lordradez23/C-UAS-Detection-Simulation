"""Makes the files the website needs but the repository does not keep, in website/public.

* ``recordings/``: every scenario, as the console would show it
* ``engine.zip``: the simulator itself, unchanged, and its scenarios
* ``python/``: Python for browsers (Pyodide), from its official release

Run from the repository's root: ``uv run python website/prepare.py``
"""

import hashlib
import json
import tarfile
import urllib.request
import zipfile
from pathlib import Path

from cuas.console.saved import save_all

ROOT = Path(__file__).parent.parent
PUBLIC = ROOT / "website" / "public"
CACHE = ROOT / "website" / ".cache"

VERSION = "314.0.8"
RELEASE = (
    f"https://github.com/pyodide/pyodide/releases/download/{VERSION}/pyodide-{VERSION}.tar.bz2"
)
SHA256 = "ce4ac9b450c22b1cee278ddda7c12ee5b83acb1f967d0675fff189be6739e574"
CORE = ("pyodide.mjs", "pyodide.asm.mjs", "pyodide.asm.wasm", "python_stdlib.zip")
LOCK = "pyodide-lock.json"
PACKAGES = ("numpy", "scipy", "pydantic", "pyyaml", "threadpoolctl")


def _with_dependencies(listed: dict[str, dict[str, list[str]]]) -> set[str]:
    wanted: set[str] = set()
    waiting = list(PACKAGES)
    while waiting:
        name = waiting.pop().replace("_", "-")
        if name not in wanted:
            wanted.add(name)
            waiting += listed[name]["depends"]
    return wanted


def _contents(archive: Path, names: set[str]) -> dict[str, bytes]:
    """Reads in the order of the archive: going back in it would mean unpacking it again."""
    found: dict[str, bytes] = {}
    with tarfile.open(archive, "r|bz2") as release:
        for member in release:
            name = Path(member.name).name
            if name in names and (content := release.extractfile(member)) is not None:
                found[name] = content.read()
            if len(found) == len(names):
                return found
    raise SystemExit(f"{archive.name} lacks {sorted(names - found.keys())}")


def python(folder: Path) -> None:
    if (folder / "VERSION").is_file() and (folder / "VERSION").read_text() == VERSION:
        return
    CACHE.mkdir(exist_ok=True)
    archive = CACHE / f"pyodide-{VERSION}.tar.bz2"
    if not archive.is_file():
        print(f"downloading {RELEASE}")
        urllib.request.urlretrieve(RELEASE, archive)
    with archive.open("rb") as file:
        found = hashlib.file_digest(file, "sha256").hexdigest()
    if found != SHA256:
        archive.unlink()
        raise SystemExit(f"the downloaded {archive.name} is not the expected file")
    folder.mkdir(parents=True, exist_ok=True)
    lock = json.loads(_contents(archive, {LOCK})[LOCK])
    # Only what the simulator uses, so that the list names no file that is missing here.
    lock["packages"] = {
        n: lock["packages"][n] for n in sorted(_with_dependencies(lock["packages"]))
    }
    (folder / LOCK).write_text(json.dumps(lock))
    wanted = {*CORE, *(entry["file_name"] for entry in lock["packages"].values())}
    for name, content in _contents(archive, wanted).items():
        (folder / name).write_bytes(content)
    (folder / "VERSION").write_text(VERSION)


def engine(path: Path) -> None:
    source, static = ROOT / "src", ROOT / "src/cuas/console/static"
    files = [p for p in (source / "cuas").rglob("*") if p.is_file() and static not in p.parents]
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for file in sorted(files):
            if "__pycache__" not in file.parts:
                archive.write(file, file.relative_to(source))
        for file in sorted((ROOT / "scenarios").rglob("*.yaml")):
            archive.write(file, file.relative_to(ROOT))


if __name__ == "__main__":
    PUBLIC.mkdir(exist_ok=True)
    python(PUBLIC / "python")
    engine(PUBLIC / "engine.zip")
    save_all(ROOT / "scenarios", PUBLIC / "recordings")
    size = sum(p.stat().st_size for p in (PUBLIC / "python").iterdir())
    print(
        f"Python {size / 1e6:.0f} MB, engine {(PUBLIC / 'engine.zip').stat().st_size / 1e6:.1f} MB"
    )
