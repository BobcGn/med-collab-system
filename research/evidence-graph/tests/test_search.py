"""Search semantics: ranking, bounds, whitelists, unreachable paths."""

from __future__ import annotations

from pathlib import Path

import pytest

from evidence_graph.build import build
from evidence_graph.schema import EdgeType, NodeType
from evidence_graph.search import (
    filter_nodes,
    find,
    impact,
    neighbors,
    parse_relations,
    path,
    policy_coverage,
    trace,
)


@pytest.fixture
def graph(synthetic_repo: Path):
    return build(synthetic_repo).graph


def test_find_ranks_results_above_claims(graph):
    results = find(graph, "E3", limit=5)
    assert results, "expected matches for an experiment id"
    assert results[0].type in {NodeType.TRAINING_RUN, NodeType.RESEARCH_RESULT}


def test_find_requires_a_query(graph):
    with pytest.raises(ValueError):
        find(graph, "   ")


def test_find_type_filter_is_respected(graph):
    results = find(graph, "E3", limit=20, node_type=NodeType.TRAINING_RUN)
    assert results
    assert all(node.type is NodeType.TRAINING_RUN for node in results)


def test_filter_matches_attributes(graph):
    nodes = filter_nodes(graph, NodeType.DATASET_SPLIT, {"dataset": "BUS-BRA"})
    assert {node.attributes["split"] for node in nodes} >= {"all", "train", "val", "test"}


def test_parse_relations_rejects_unknown_names():
    assert parse_relations(["SUPPORTED_BY,CITES"]) == {EdgeType.SUPPORTED_BY, EdgeType.CITES}
    assert parse_relations(None) is None
    with pytest.raises(ValueError):
        parse_relations(["NOT_A_RELATION"])


def test_neighbors_respect_depth_and_edge_whitelist(graph):
    one_hop = neighbors(graph, "claim:C1", depth=1, relations={EdgeType.SUPPORTED_BY})
    assert one_hop
    assert all(distance == 1 for _, distance in one_hop)

    limited = neighbors(graph, "claim:C1", depth=1, relations={EdgeType.CITES})
    assert limited == []

    deeper = neighbors(graph, "policy:4.4", depth=2, relations={EdgeType.CONSTRAINS})
    assert all(distance == 1 for _, distance in deeper)


def test_neighbors_reject_unknown_direction(graph):
    with pytest.raises(ValueError):
        graph.neighbors("claim:C1", 1, None, "sideways")


def test_path_requires_a_connection(graph):
    trail = path(graph, "policy:4.4", "endpoint:segmentation-service:POST:/api/v1/segment")
    assert [edge.relation for edge in trail] == [EdgeType.CONSTRAINS]

    with pytest.raises(KeyError):
        path(graph, "claim:C1", "endpoint:segmentation-service:GET:/health")


def test_trace_walks_claims_to_evidence(graph):
    steps = trace(graph, "claim:C1")
    assert steps[0].node.id == "claim:C1"
    assert all(step.node.type is NodeType.EVIDENCE_FILE for step in steps[1:])


def test_trace_rejects_non_provenance_start(graph):
    with pytest.raises(ValueError):
        trace(graph, "endpoint:segmentation-service:GET:/health")


def test_impact_reaches_evaluations_but_not_peer_runs(graph):
    entries = impact(graph, run_id="E3-seed42", depth=3)
    kinds = {entry.node.type for entry in entries}
    assert NodeType.EVALUATION in kinds
    assert not any(entry.node.id.startswith("run:E0") for entry in entries)


def test_impact_requires_a_seed(graph):
    with pytest.raises(ValueError):
        impact(graph)


def test_impact_reports_unknown_seed(graph):
    with pytest.raises(KeyError):
        impact(graph, bundle_sha="f" * 64)


def test_policy_coverage_is_explicit(graph):
    covered = policy_coverage(graph, "4.4")
    paths = {node.attributes["path"] for node in covered}
    assert paths == {"/api/v1/segment", "/api/v1/segment/batch", "/api/v1/research/segment"}

    assert policy_coverage(graph, "1") == []

    with pytest.raises(ValueError):
        policy_coverage(graph, "claim:C1")
