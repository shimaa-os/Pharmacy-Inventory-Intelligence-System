"""Golden test: the fixture output must equal the SHA-256 values stored in the repository.

Comparing two files generated in the same run is not enough; the stored values must pass on
Windows (development) and on Linux (CI) (plan section 4.4). To update the stored manifest after a
deliberate change of generator behaviour, run ``python tests/datagen/update_golden.py`` from
``backend`` and review the reason for the change in the same pull request.
"""

import hashlib
import json
import re
from pathlib import Path, PurePosixPath

import pytest

from apps.datagen.generator.config import fixture_profile
from apps.datagen.generator.writers import generate_dataset

GOLDEN = Path(__file__).parent / "golden" / "fixture_manifest.json"


@pytest.fixture(scope="module")
def generated(tmp_path_factory):
    out = tmp_path_factory.mktemp("fixture")
    manifest = generate_dataset(fixture_profile(), out)
    return out, manifest


def test_output_equals_the_stored_golden_manifest(generated):
    out, manifest = generated
    stored = json.loads(GOLDEN.read_text(encoding="utf-8"))
    assert manifest == stored
    written = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    assert written == stored


def test_every_listed_file_hashes_to_its_stored_sha256(generated):
    out, _ = generated
    stored = json.loads(GOLDEN.read_text(encoding="utf-8"))
    assert [f["path"] for f in stored["files"]] == sorted(f["path"] for f in stored["files"])
    for entry in stored["files"]:
        data = (out / entry["path"]).read_bytes()
        assert hashlib.sha256(data).hexdigest() == entry["sha256"], entry["path"]
        if entry["path"].endswith(".csv"):  # the JSON report lists its issue count as "rows"
            assert data.count(b"\n") - 1 == entry["rows"], entry["path"]  # minus the header


def test_the_output_directory_holds_exactly_the_listed_files(generated):
    out, manifest = generated
    listed = {f["path"] for f in manifest["files"]} | {"manifest.json"}
    assert {p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()} == listed


def test_files_use_lf_line_endings_utf8_and_no_carriage_return(generated):
    out, manifest = generated
    for name in [f["path"] for f in manifest["files"]] + ["manifest.json"]:
        data = (out / name).read_bytes()
        assert b"\r" not in data, name
        assert data.endswith(b"\n"), name
        data.decode("utf-8")


def test_manifest_has_no_varying_or_machine_specific_metadata(generated):
    out, manifest = generated
    assert set(manifest) == {
        "schema_version",
        "profile",
        "seed",
        "config_digest",
        "period",
        "files",
    }
    text = (out / "manifest.json").read_text(encoding="utf-8")
    assert str(out) not in text and "\\" not in text
    assert not re.search(r"[A-Za-z]:|/Users/|/home/|/tmp/", text)
    assert not re.search(r"\d{4}-\d\d-\d\dT\d\d:\d\d", text)  # no timestamps at all
    for entry in manifest["files"]:
        assert set(entry) == {"path", "rows", "sha256"}
        path = PurePosixPath(entry["path"])  # relative, with "/" separators (plan section 4.4)
        assert not path.is_absolute() and ".." not in path.parts
        assert "\\" not in entry["path"] and ":" not in entry["path"]


def test_generating_twice_in_different_directories_gives_identical_files(tmp_path):
    a = generate_dataset(fixture_profile(), tmp_path / "a")
    b = generate_dataset(fixture_profile(), tmp_path / "b")
    assert a == b


def test_a_different_seed_changes_the_digests(tmp_path):
    from dataclasses import replace

    stored = json.loads(GOLDEN.read_text(encoding="utf-8"))
    other = generate_dataset(replace(fixture_profile(), seed=1), tmp_path)
    assert other["config_digest"] != stored["config_digest"]
    assert other["files"] != stored["files"]


@pytest.mark.parametrize("hash_seed", ["0", "1", "12345"])
def test_output_does_not_depend_on_python_hash_randomization(hash_seed, tmp_path):
    """A different ``PYTHONHASHSEED`` must not change a single byte (no set or dict-order leaks)."""
    import os
    import subprocess
    import sys

    backend = Path(__file__).resolve().parents[2]
    script = (
        "import sys; from pathlib import Path; sys.path.insert(0, sys.argv[1]);"
        "from apps.datagen.generator.config import fixture_profile;"
        "from apps.datagen.generator.writers import generate_dataset;"
        "generate_dataset(fixture_profile(), Path(sys.argv[2]))"
    )
    env = {**os.environ, "PYTHONHASHSEED": hash_seed}
    subprocess.run([sys.executable, "-c", script, str(backend), str(tmp_path)], check=True, env=env)
    produced = json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8"))
    assert produced == json.loads(GOLDEN.read_text(encoding="utf-8"))
