"""Schema red lines: identity fields, forbidden relations, whitelists."""

from __future__ import annotations

import pytest

from evidence_graph.graph import Node
from evidence_graph.provenance import SourceRef
from evidence_graph.schema import (
    FORBIDDEN_RELATIONS,
    EdgeType,
    GraphBuildError,
    NodeType,
    attr_allowed,
    validate_edge_type,
    validate_node_attributes,
)

SOURCE = SourceRef(file="docs/hospital-ai-boundary-policy.md", anchor="line:1", sha256="0" * 64)


def test_identity_fields_are_never_allowed():
    for field_name in ("ownerId", "hospitalId", "patientId", "patientName", "actorId"):
        for node_type in NodeType:
            assert attr_allowed(node_type, field_name) is False


def test_forbidden_relations_are_rejected_case_insensitively():
    for relation in FORBIDDEN_RELATIONS:
        with pytest.raises(GraphBuildError):
            validate_edge_type(relation)
        with pytest.raises(GraphBuildError):
            validate_edge_type(relation.lower())


def test_unknown_relations_are_rejected():
    with pytest.raises(GraphBuildError):
        validate_edge_type("INVENTED_RELATION")


def test_allowed_relation_roundtrips():
    assert validate_edge_type("SUPPORTED_BY") is EdgeType.SUPPORTED_BY
    assert validate_edge_type("supported_by") is EdgeType.SUPPORTED_BY


def test_unknown_attribute_is_rejected():
    with pytest.raises(GraphBuildError):
        validate_node_attributes(NodeType.RESEARCH_RESULT, {"surprise": 1})


def test_claim_summary_length_is_enforced():
    with pytest.raises(GraphBuildError):
        validate_node_attributes(NodeType.CLAIM, {"claim_id": "C1", "summary": "x" * 200})
    validate_node_attributes(NodeType.CLAIM, {"claim_id": "C1", "summary": "ok"})


def test_node_requires_source():
    with pytest.raises(GraphBuildError):
        Node(
            id="result:x",
            type=NodeType.RESEARCH_RESULT,
            label="x",
            attributes={"result_id": "x"},
            source=None,  # type: ignore[arg-type]
        )


def test_node_with_identity_attribute_cannot_be_constructed():
    with pytest.raises(GraphBuildError):
        Node(
            id="result:x",
            type=NodeType.RESEARCH_RESULT,
            label="x",
            attributes={"result_id": "x", "patientId": "p-1"},
            source=SOURCE,
        )
