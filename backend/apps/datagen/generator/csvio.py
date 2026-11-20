"""CSV reading and chunked CSV writing shared by the generator and the defect injector."""

from __future__ import annotations

import csv
import hashlib
from collections.abc import Iterable, Iterator, Sequence
from contextlib import ExitStack
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import TextIO

DEFAULT_CHUNK_SIZE = 10_000


def _cell(value: object) -> str:
    if isinstance(value, Decimal):
        return format(value, "f")
    return str(value)


class CsvSink:
    """A CSV file written in chunks; the content does not depend on the chunk size."""

    def __init__(
        self, stack: ExitStack, path: Path, columns: Sequence[str], chunk_size: int
    ) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self.rows = 0
        self._chunk_size = max(1, chunk_size)
        self._buffer: list[list[str]] = []
        self._handle: TextIO = stack.enter_context(path.open("w", encoding="utf-8", newline=""))
        self._writer = csv.writer(self._handle, lineterminator="\n")
        self._writer.writerow(columns)
        stack.callback(self.flush)

    def write(self, rows: Iterable[Sequence[object]]) -> None:
        for row in rows:
            self._buffer.append([_cell(value) for value in row])
            self.rows += 1
            if len(self._buffer) >= self._chunk_size:
                self.flush()

    def flush(self) -> None:
        if self._buffer:
            self._writer.writerows(self._buffer)
            self._buffer.clear()


@dataclass(frozen=True)
class WrittenFile:
    """A finished file that is listed in the manifest (same fields as a closed ``CsvSink``)."""

    path: Path
    rows: int


def read_header(path: Path) -> list[str]:
    with path.open(encoding="utf-8", newline="") as handle:
        return next(csv.reader(handle))


def read_rows(path: Path) -> Iterator[list[str]]:
    """The data rows of a CSV file as lists of strings (the header row is skipped)."""
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.reader(handle)
        next(reader, None)
        yield from reader


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()
