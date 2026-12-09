"""Importer building blocks shared by every source adapter."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from evidence_graph.graph import Edge, Node
from evidence_graph.provenance import SourceRef, file_sha256
from evidence_graph.schema import EdgeType, GraphBuildError, NodeType


@dataclass(frozen=True, slots=True)
class ImportResult:
    """Records contributed by one importer, plus notes for ``stats``."""

    nodes: list[Node]
    edges: list[Edge]
    notes: dict[str, object]

    def extend(self, other: ImportResult) -> ImportResult:
        return ImportResult(
            nodes=[*self.nodes, *other.nodes],
            edges=[*self.edges, *other.edges],
            notes={**self.notes, **other.notes},
        )


def empty_result(**notes: object) -> ImportResult:
    return ImportResult(nodes=[], edges=[], notes=dict(notes))


class RepoContext:
    """Resolves repository-relative paths and caches file digests."""

    def __init__(self, root: Path | str) -> None:
        self.root = Path(root).resolve()
        self._digests: dict[str, str] = {}

    def path(self, relative: str) -> Path:
        target = self.root / relative
        if not target.exists():
            raise GraphBuildError(f"required input is missing: {relative}")
        return target

    def optional(self, relative: str) -> Path | None:
        target = self.root / relative
        return target if target.exists() else None

    def digest(self, relative: str) -> str:
        if relative not in self._digests:
            self._digests[relative] = file_sha256(self.path(relative))
        return self._digests[relative]

    def ref(self, relative: str, anchor: str) -> SourceRef:
        return SourceRef(file=relative, anchor=anchor, sha256=self.digest(relative))

    def node(
        self,
        node_id: str,
        node_type: NodeType,
        label: str,
        attributes: dict[str, object],
        relative: str,
        anchor: str,
    ) -> Node:
        return Node(
            id=node_id,
            type=node_type,
            label=label,
            attributes={key: value for key, value in attributes.items() if value is not None},
            source=self.ref(relative, anchor),
        )

    def edge(
        self,
        source_id: str,
        target_id: str,
        relation: EdgeType,
        relative: str,
        anchor: str,
    ) -> Edge:
        return Edge(
            source_id=source_id,
            target_id=target_id,
            relation=relation,
            source=self.ref(relative, anchor),
        )


def row_anchor(header_index: int) -> str:
    """1-based file row for a CSV record, accounting for the header line."""

    return f"row:{header_index}"


def pointer_anchor(*parts: str | int) -> str:
    escaped = []
    for part in parts:
        token = str(part).replace("~", "~0").replace("/", "~1")
        if token == "":
            continue
        escaped.append(token)
    return "pointer:/" + "/".join(escaped)
