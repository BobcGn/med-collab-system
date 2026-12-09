"""Provenance anchors: where a fact lives, and how to prove it has not drifted.

A :class:`SourceRef` is the only accepted evidence for a node or edge. It holds a
repository-relative path, a human-checkable anchor and the SHA-256 of the file it
was read from, so an auditor can re-verify every claim without the original data.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path

_ANCHOR_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("line", re.compile(r"^line:(\d+)$")),
    ("row", re.compile(r"^row:(\d+)$")),
    ("pointer", re.compile(r"^pointer:(/(?:.*))$")),
)


class ProvenanceError(ValueError):
    """Raised when a source anchor is malformed or no longer verifiable."""


def file_sha256(path: Path | str) -> str:
    """Return the SHA-256 hex digest of a file's bytes."""

    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


@dataclass(frozen=True, slots=True)
class SourceRef:
    """A verifiable pointer into a repository file."""

    file: str
    anchor: str
    sha256: str

    def __post_init__(self) -> None:
        self._validate_anchor(self.anchor)
        if not re.fullmatch(r"[0-9a-f]{64}", self.sha256):
            raise ProvenanceError(f"sha256 must be 64 lowercase hex characters: {self.sha256!r}")
        if Path(self.file).is_absolute():
            raise ProvenanceError(f"source path must be repository relative: {self.file!r}")
        if ".." in Path(self.file).parts:
            raise ProvenanceError(f"source path must not escape the repository: {self.file!r}")

    @staticmethod
    def _validate_anchor(anchor: str) -> None:
        if any(pattern.match(anchor) for _, pattern in _ANCHOR_PATTERNS):
            return
        raise ProvenanceError(
            f"anchor must be line:<n>, row:<n> or pointer:/<json/path>, got {anchor!r}"
        )

    @property
    def kind(self) -> str:
        for name, pattern in _ANCHOR_PATTERNS:
            if pattern.match(self.anchor):
                return name
        raise ProvenanceError(f"unreachable anchor kind for {self.anchor!r}")

    def to_dict(self) -> dict[str, str]:
        return {"file": self.file, "anchor": self.anchor, "sha256": self.sha256}

    @classmethod
    def from_dict(cls, payload: dict[str, object]) -> SourceRef:
        try:
            return cls(
                file=str(payload["file"]),
                anchor=str(payload["anchor"]),
                sha256=str(payload["sha256"]),
            )
        except KeyError as error:
            raise ProvenanceError(f"SourceRef is missing {error.args[0]!r}") from error


def verify(repo_root: Path | str, refs: list[SourceRef]) -> list[str]:
    """Return one human-readable problem string per unverifiable reference."""

    root = Path(repo_root)
    problems: list[str] = []
    for ref in refs:
        target = root / ref.file
        if not target.is_file():
            problems.append(f"{ref.file}: file is missing")
            continue
        actual = file_sha256(target)
        if actual != ref.sha256:
            problems.append(f"{ref.file}: SHA-256 changed ({ref.sha256} -> {actual})")
            continue
        problem = _check_anchor(target, ref)
        if problem:
            problems.append(f"{ref.file}: {problem}")
    return problems


def _check_anchor(target: Path, ref: SourceRef) -> str | None:
    try:
        text = target.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return "anchor type requires UTF-8 text"
    match = re.match(r"^(line|row|pointer):(.+)$", ref.anchor)
    assert match is not None
    kind, value = match.groups()
    if kind == "line":
        line_number = int(value)
        total = len(text.splitlines())
        if not 1 <= line_number <= total:
            return f"line {line_number} outside 1..{total}"
        return None
    if kind == "row":
        row_index = int(value)
        total = len(text.splitlines())
        if not 1 <= row_index <= total:
            return f"row {row_index} outside 1..{total}"
        return None
    try:
        document = json.loads(text)
    except json.JSONDecodeError:
        return "pointer anchor requires JSON content"
    cursor: object = document
    for part in [segment for segment in value.split("/") if segment]:
        token = part.replace("~1", "/").replace("~0", "~")
        if isinstance(cursor, dict):
            if token not in cursor:
                return f"pointer {value} missing key {token!r}"
            cursor = cursor[token]
        elif isinstance(cursor, list):
            if not token.isdigit() or int(token) >= len(cursor):
                return f"pointer {value} has invalid list index {token!r}"
            cursor = cursor[int(token)]
        else:
            return f"pointer {value} descends into a scalar at {token!r}"
    return None
