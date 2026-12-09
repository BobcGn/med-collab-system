"""Provenance anchors: validation and drift detection."""

from __future__ import annotations

from pathlib import Path

import pytest

from evidence_graph.provenance import (
    ProvenanceError,
    SourceRef,
    file_sha256,
    verify,
)


def test_anchor_kinds_are_accepted():
    for anchor in ("line:1", "row:2", "pointer:/a/b", "pointer:/"):
        SourceRef(file="a.md", anchor=anchor, sha256="0" * 64)


def test_bad_anchors_are_rejected():
    for anchor in ("1", "line:", "row:x", "pointer:a", ""):
        with pytest.raises(ProvenanceError):
            SourceRef(file="a.md", anchor=anchor, sha256="0" * 64)


def test_absolute_and_escaping_paths_are_rejected():
    with pytest.raises(ProvenanceError):
        SourceRef(file="/etc/passwd", anchor="line:1", sha256="0" * 64)
    with pytest.raises(ProvenanceError):
        SourceRef(file="../outside.md", anchor="line:1", sha256="0" * 64)


def test_sha_must_be_hex():
    with pytest.raises(ProvenanceError):
        SourceRef(file="a.md", anchor="line:1", sha256="not-a-digest")


def test_verify_flags_missing_changed_and_out_of_range(tmp_path: Path):
    target = tmp_path / "doc.md"
    target.write_text("line one\nline two\n", encoding="utf-8")
    digest = file_sha256(target)
    good = SourceRef(file="doc.md", anchor="line:2", sha256=digest)
    assert verify(tmp_path, [good]) == []

    stale = SourceRef(file="doc.md", anchor="line:1", sha256="1" * 64)
    assert "SHA-256 changed" in verify(tmp_path, [stale])[0]

    out_of_range = SourceRef(file="doc.md", anchor="line:99", sha256=digest)
    assert "outside" in verify(tmp_path, [out_of_range])[0]

    missing = SourceRef(file="absent.md", anchor="line:1", sha256=digest)
    assert "missing" in verify(tmp_path, [missing])[0]


def test_pointer_anchor_is_checked_against_json(tmp_path: Path):
    document = tmp_path / "doc.json"
    document.write_text('{"runs": [{"seed": 42}]}', encoding="utf-8")
    digest = file_sha256(document)
    assert verify(tmp_path, [SourceRef("doc.json", "pointer:/runs/0/seed", digest)]) == []
    problems = verify(tmp_path, [SourceRef("doc.json", "pointer:/runs/5", digest)])
    assert problems and "invalid list index" in problems[0]

    text_only = tmp_path / "plain.md"
    text_only.write_text("no json", encoding="utf-8")
    problems = verify(
        tmp_path, [SourceRef("plain.md", "pointer:/x", file_sha256(text_only))]
    )
    assert problems and "requires JSON" in problems[0]
