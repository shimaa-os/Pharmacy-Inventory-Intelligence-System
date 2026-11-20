"""Rewrite the stored golden manifest of the fixture profile (a deliberate, reviewed step).

Run from ``backend``: ``python tests/datagen/update_golden.py``. Not collected by pytest.
"""

import sys
import tempfile
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BACKEND))

from apps.datagen.generator.config import fixture_profile  # noqa: E402
from apps.datagen.generator.writers import generate_reference  # noqa: E402

GOLDEN = Path(__file__).parent / "golden" / "fixture_manifest.json"

if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        generate_reference(fixture_profile(), Path(directory))
        text = (Path(directory) / "manifest.json").read_bytes()
    GOLDEN.parent.mkdir(parents=True, exist_ok=True)
    GOLDEN.write_bytes(text)
    print(f"wrote {GOLDEN}")
