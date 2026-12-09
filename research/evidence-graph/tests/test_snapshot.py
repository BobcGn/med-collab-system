"""Snapshot hygiene: no identity fields, no forbidden relations in the artifact."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from evidence_graph.schema import FORBIDDEN_RELATIONS, PII_FIELDS

SNAPSHOT = Path(__file__).resolve().parents[1] / "snapshot" / "graph-public.json"


@pytest.fixture(scope="module")
def snapshot() -> dict:
    if not SNAPSHOT.is_file():
        pytest.fail("snapshot is missing; run `python -m evidence_graph.cli build` first")
    return json.loads(SNAPSHOT.read_text(encoding="utf-8"))


def _attribute_keys(snapshot: dict) -> list[str]:
    return [
        key
        for node in snapshot.get("nodes", [])
        for key in node.get("attributes", {})
    ]


def test_snapshot_has_no_identity_attributes(snapshot: dict):
    found = sorted({key for key in _attribute_keys(snapshot) if key in PII_FIELDS})
    assert found == []


def test_snapshot_has_no_forbidden_relations(snapshot: dict):
    relations = {edge.get("relation", "").upper() for edge in snapshot.get("edges", [])}
    assert relations & FORBIDDEN_RELATIONS == set()


def test_every_snapshot_record_has_a_source(snapshot: dict):
    for node in snapshot.get("nodes", []):
        source = node.get("source")
        assert source and source.get("file") and source.get("anchor") and source.get("sha256")
    for edge in snapshot.get("edges", []):
        provenance = edge.get("provenance")
        assert provenance and provenance.get("file") and provenance.get("anchor")


def test_snapshot_excludes_clinical_node_types(snapshot: dict):
    types = {node.get("type") for node in snapshot.get("nodes", [])}
    assert not types & {"Report", "AnalysisResult", "MedicalImage", "Patient"}