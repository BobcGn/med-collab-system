"""Build behaviour: determinism, required sources, and expected coverage."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from evidence_graph.build import build, publish
from evidence_graph.graph import GraphBuildError, build_graph, load_snapshot
from evidence_graph.importers.model_bundles import import_model_bundles
from evidence_graph.schema import EdgeType, NodeType


def test_synthetic_build_covers_every_source(synthetic_repo: Path):
    report = build(synthetic_repo)
    notes = report.notes
    assert notes["busbra_images"] == 3
    assert notes["busbra_cases"] == 2
    assert notes["bundles"] == 1
    assert notes["moe_runs"] == 1
    assert notes["busi_test_rows"] == 1
    assert notes["claims"] == 2
    assert notes["papers"] == 2
    assert notes["runtime_records"] == 1
    assert notes["unresolved_claim_sources"] == []

    types = report.graph.stats()["nodes_by_type"]
    assert types["ResearchResult"] == 1
    assert types["ResearchArtifact"] == 1
    # One bundle exists locally; the runtime export only references a second one.
    assert types["ModelBundle"] == 2
    referenced = [
        node
        for node in report.graph.nodes_of_type(NodeType.MODEL_BUNDLE)
        if node.attributes.get("referenced_only")
    ]
    assert len(referenced) == 1
    assert types["TrainingRun"] == 2
    # BUSI train/val/test, BUS-BRA dataset + train/val/test, BUSI curated selection.
    assert types["DatasetSplit"] == 8


def test_build_is_deterministic(synthetic_repo: Path):
    first = build(synthetic_repo).graph.to_dict()
    second = build(synthetic_repo).graph.to_dict()
    assert json.dumps(first, sort_keys=True) == json.dumps(second, sort_keys=True)


def test_snapshot_roundtrip_and_digests(synthetic_repo: Path):
    report = build(synthetic_repo)
    output = synthetic_repo / "snapshot"
    written = publish(report, output, synthetic_repo)

    snapshot = load_snapshot(written["snapshot"])
    assert snapshot.stats() == report.graph.stats()

    digests = json.loads(Path(written["digests"]).read_text(encoding="utf-8"))
    assert digests["snapshot_sha256"]
    assert digests["sources"]
    assert all(len(digest) == 64 for digest in digests["sources"].values())


def test_missing_inputs_downgrade_instead_of_crashing(tmp_path: Path):
    report = build(tmp_path)
    assert report.graph.stats()["nodes"] == 0
    assert report.notes["bundles"] == 0
    assert report.notes["runtime_records"] == 0
    assert report.notes["claims"] == 0


def test_identity_fields_in_runtime_export_fail_the_build(synthetic_repo: Path):
    export = synthetic_repo / ".data/evidence-graph/research-results.json"
    payload = json.loads(export.read_text(encoding="utf-8"))
    payload[0]["hospitalId"] = "hospital-1"
    export.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(GraphBuildError, match="identity fields"):
        build(synthetic_repo)


def test_duplicate_node_with_different_content_is_rejected(synthetic_repo: Path):
    report = build(synthetic_repo)
    nodes = report.graph.nodes
    duplicate = [node for node in nodes if node.id.startswith("result:")]
    with pytest.raises(GraphBuildError, match="declared twice"):
        altered = duplicate[0].__class__(
            id=duplicate[0].id,
            type=duplicate[0].type,
            label="different",
            attributes=duplicate[0].attributes,
            source=duplicate[0].source,
        )
        build_graph([duplicate[0], altered], [])


def test_claim_edges_point_at_evidence_files(synthetic_repo: Path):
    report = build(synthetic_repo)
    edges = [edge for edge in report.graph.edges if edge.relation is EdgeType.SUPPORTED_BY]
    assert edges
    for edge in edges:
        assert edge.source_id.startswith("claim:")
        assert report.graph.node(edge.target_id).type is NodeType.EVIDENCE_FILE


def test_bundle_import_links_run_to_split(synthetic_repo: Path):
    context = __import__("evidence_graph.importers._common", fromlist=["RepoContext"]).RepoContext(
        synthetic_repo
    )
    result = import_model_bundles(context)
    relations = {edge.relation for edge in result.edges}
    assert EdgeType.BUILT_FROM in relations
    assert EdgeType.TRAINED_ON in relations
