"""Build orchestration: run every importer, then emit a snapshot and digest index."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from evidence_graph.graph import EvidenceGraph, build_graph, write_snapshot
from evidence_graph.importers import (
    ImportResult,
    RepoContext,
    import_busbra_metadata,
    import_busi_evidence,
    import_claims,
    import_model_bundles,
    import_moe_evidence,
    import_policy,
    import_references,
    import_research_results,
)
from evidence_graph.provenance import SourceRef, verify
from evidence_graph.schema import GraphBuildError


@dataclass
class BuildReport:
    """Graph plus the provenance metadata needed to reproduce it."""

    graph: EvidenceGraph
    notes: dict[str, Any] = field(default_factory=dict)

    def summary(self) -> dict[str, Any]:
        payload = self.graph.stats()
        payload.update(
            {
                "runtime_records": int(self.notes.get("runtime_records", 0)),
                "unresolved_claim_sources": list(self.notes.get("unresolved_claim_sources", [])),
                "notes": self.notes,
            }
        )
        return payload


def build(repo_root: Path | str) -> BuildReport:
    """Run all importers against ``repo_root`` and return the assembled graph."""

    context = RepoContext(repo_root)
    sources: list[ImportResult] = [
        import_busbra_metadata(context),
        import_model_bundles(context),
        import_moe_evidence(context),
        import_busi_evidence(context),
        import_policy(context),
        import_references(context),
        import_research_results(context),
        import_claims(context),
    ]
    nodes = [node for source in sources for node in source.nodes]
    edges = [edge for source in sources for edge in source.edges]
    notes: dict[str, Any] = {}
    for source in sources:
        notes.update(source.notes)

    graph = build_graph(nodes, edges)
    _assert_references_verifiable(context, graph)
    return BuildReport(graph=graph, notes=notes)


def publish(report: BuildReport, output_dir: Path | str, repo_root: Path | str) -> dict[str, str]:
    """Write the snapshot and its source digest index; return the written paths."""

    directory = Path(output_dir)
    snapshot_path = directory / "graph-public.json"
    digests_path = directory / "source-digests.json"
    snapshot_sha = write_snapshot(report.graph, snapshot_path)
    digests = _source_digests(report.graph, Path(repo_root), snapshot_path, snapshot_sha)
    digests_path.write_text(
        json.dumps(digests, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return {"snapshot": str(snapshot_path), "digests": str(digests_path)}


def _assert_references_verifiable(context: RepoContext, graph: EvidenceGraph) -> None:
    refs = [node.source for node in graph.nodes]
    refs.extend(edge.source for edge in graph.edges)
    problems = verify(context.root, _unique(refs))
    if problems:
        raise GraphBuildError(
            "provenance verification failed:\n"
            + "\n".join(f"  - {problem}" for problem in problems)
        )


def _unique(refs: list[SourceRef]) -> list[SourceRef]:
    seen: dict[tuple[str, str, str], SourceRef] = {}
    for ref in refs:
        seen[(ref.file, ref.anchor, ref.sha256)] = ref
    return [seen[key] for key in sorted(seen)]


def _source_digests(
    graph: EvidenceGraph,
    repo_root: Path,
    snapshot_path: Path,
    snapshot_sha: str,
) -> dict[str, Any]:
    files: dict[str, str] = {}
    for node in graph.nodes:
        files[node.source.file] = node.source.sha256
    for edge in graph.edges:
        files[edge.source.file] = edge.source.sha256
    relative_snapshot = (
        str(snapshot_path.relative_to(repo_root))
        if snapshot_path.is_relative_to(repo_root)
        else str(snapshot_path)
    )
    return {
        "snapshot": relative_snapshot,
        "snapshot_sha256": snapshot_sha,
        "sources": dict(sorted(files.items())),
        "stats": graph.stats(),
    }
