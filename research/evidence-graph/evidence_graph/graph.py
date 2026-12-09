"""Graph container with deterministic serialization and provenance checks."""

from __future__ import annotations

import json
from collections import defaultdict, deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from evidence_graph.provenance import SourceRef
from evidence_graph.schema import (
    EdgeType,
    GraphBuildError,
    NodeType,
    require_source,
    validate_edge_type,
    validate_node_attributes,
)

SNAPSHOT_SCHEMA_VERSION = 1


@dataclass(frozen=True, slots=True)
class Node:
    """A typed provenance record with a verifiable source."""

    id: str
    type: NodeType
    label: str
    attributes: dict[str, Any]
    source: SourceRef

    def __post_init__(self) -> None:
        if not self.id:
            raise GraphBuildError("node id must not be empty")
        if not isinstance(self.type, NodeType):
            raise GraphBuildError(f"node {self.id!r} has unknown type {self.type!r}")
        require_source(self.type, self.source)
        validate_node_attributes(self.type, self.attributes)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "type": self.type.value,
            "label": self.label,
            "attributes": dict(self.attributes),
            "source": self.source.to_dict(),
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> Node:
        return cls(
            id=str(payload["id"]),
            type=NodeType(payload["type"]),
            label=str(payload["label"]),
            attributes=dict(payload.get("attributes", {})),
            source=SourceRef.from_dict(payload["source"]),
        )


@dataclass(frozen=True, slots=True)
class Edge:
    """A directed provenance relation with its own source."""

    source_id: str
    target_id: str
    relation: EdgeType
    source: SourceRef
    attributes: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not isinstance(self.relation, EdgeType):
            raise GraphBuildError(f"unknown relation {self.relation!r}")
        require_source(NodeType.CLAIM, self.source)
        if not self.source_id or not self.target_id:
            raise GraphBuildError("edge endpoints must not be empty")

    def to_dict(self) -> dict[str, Any]:
        return {
            "source": self.source_id,
            "target": self.target_id,
            "relation": self.relation.value,
            "attributes": dict(self.attributes),
            "provenance": self.source.to_dict(),
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> Edge:
        return cls(
            source_id=str(payload["source"]),
            target_id=str(payload["target"]),
            relation=validate_edge_type(str(payload["relation"])),
            source=SourceRef.from_dict(payload["provenance"]),
            attributes=dict(payload.get("attributes", {})),
        )


class EvidenceGraph:
    """In-memory evidence graph with forward and reverse adjacency."""

    def __init__(self) -> None:
        self._nodes: dict[str, Node] = {}
        self._edges: list[Edge] = []
        self._outgoing: dict[str, list[Edge]] = defaultdict(list)
        self._incoming: dict[str, list[Edge]] = defaultdict(list)

    def add_node(self, node: Node) -> None:
        existing = self._nodes.get(node.id)
        if existing is not None:
            if existing == node:
                return
            raise GraphBuildError(
                f"node id {node.id!r} is declared twice with different content"
            )
        self._nodes[node.id] = node

    def add_edge(self, edge: Edge) -> None:
        for endpoint in (edge.source_id, edge.target_id):
            if endpoint not in self._nodes:
                raise GraphBuildError(f"edge references unknown node {endpoint!r}")
        self._edges.append(edge)
        self._outgoing[edge.source_id].append(edge)
        self._incoming[edge.target_id].append(edge)

    def __len__(self) -> int:
        return len(self._nodes)

    @property
    def nodes(self) -> list[Node]:
        return [self._nodes[key] for key in sorted(self._nodes)]

    @property
    def edges(self) -> list[Edge]:
        return sorted(
            self._edges,
            key=lambda edge: (edge.source_id, edge.relation.value, edge.target_id),
        )

    def node(self, node_id: str) -> Node:
        try:
            return self._nodes[node_id]
        except KeyError as error:
            raise KeyError(f"unknown node {node_id!r}") from error

    def has_node(self, node_id: str) -> bool:
        return node_id in self._nodes

    def outgoing(self, node_id: str, relations: set[EdgeType] | None = None) -> list[Edge]:
        edges = self._outgoing.get(node_id, [])
        if relations is None:
            return list(edges)
        return [edge for edge in edges if edge.relation in relations]

    def incoming(self, node_id: str, relations: set[EdgeType] | None = None) -> list[Edge]:
        edges = self._incoming.get(node_id, [])
        if relations is None:
            return list(edges)
        return [edge for edge in edges if edge.relation in relations]

    def nodes_of_type(self, node_type: NodeType) -> list[Node]:
        return [node for node in self.nodes if node.type is node_type]

    def neighbors(
        self,
        node_id: str,
        depth: int,
        relations: set[EdgeType] | None = None,
        direction: str = "out",
    ) -> list[tuple[str, int]]:
        """Breadth-first neighbourhood as ``(node_id, distance)`` pairs."""

        if depth < 0:
            raise ValueError("depth must not be negative")
        if direction not in {"out", "in", "both"}:
            raise ValueError("direction must be out, in or both")
        self.node(node_id)
        seen: dict[str, int] = {node_id: 0}
        queue: deque[tuple[str, int]] = deque([(node_id, 0)])
        while queue:
            current, distance = queue.popleft()
            if distance >= depth:
                continue
            next_edges: list[Edge] = []
            if direction in {"out", "both"}:
                next_edges.extend(self.outgoing(current, relations))
            if direction in {"in", "both"}:
                next_edges.extend(self.incoming(current, relations))
            for edge in sorted(next_edges, key=lambda item: (item.relation.value, item.target_id)):
                candidate = edge.target_id if edge.source_id == current else edge.source_id
                if candidate in seen:
                    continue
                seen[candidate] = distance + 1
                queue.append((candidate, distance + 1))
        return sorted(
            ((key, value) for key, value in seen.items() if key != node_id),
            key=lambda item: (item[1], item[0]),
        )

    def shortest_path(
        self,
        start_id: str,
        goal_id: str,
        relations: set[EdgeType] | None = None,
        direction: str = "both",
    ) -> list[Edge]:
        """Breadth-first shortest path; raises ``KeyError`` when unreachable."""

        self.node(start_id)
        self.node(goal_id)
        if start_id == goal_id:
            return []
        visited: set[str] = {start_id}
        queue: deque[tuple[str, list[Edge]]] = deque([(start_id, [])])
        while queue:
            current, trail = queue.popleft()
            candidates: list[Edge] = []
            if direction in {"out", "both"}:
                candidates.extend(self.outgoing(current, relations))
            if direction in {"in", "both"}:
                candidates.extend(self.incoming(current, relations))
            for edge in candidates:
                candidate = edge.target_id if edge.source_id == current else edge.source_id
                if candidate in visited:
                    continue
                next_trail = [*trail, edge]
                if candidate == goal_id:
                    return next_trail
                visited.add(candidate)
                queue.append((candidate, next_trail))
        raise KeyError(f"no path between {start_id!r} and {goal_id!r}")

    def stats(self) -> dict[str, Any]:
        by_type = defaultdict(int)
        for node in self._nodes.values():
            by_type[node.type.value] += 1
        by_relation = defaultdict(int)
        for edge in self._edges:
            by_relation[edge.relation.value] += 1
        return {
            "nodes": len(self._nodes),
            "edges": len(self._edges),
            "nodes_by_type": dict(sorted(by_type.items())),
            "edges_by_relation": dict(sorted(by_relation.items())),
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": SNAPSHOT_SCHEMA_VERSION,
            "nodes": [node.to_dict() for node in self.nodes],
            "edges": [edge.to_dict() for edge in self.edges],
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> EvidenceGraph:
        if payload.get("schema_version") != SNAPSHOT_SCHEMA_VERSION:
            raise GraphBuildError("unsupported snapshot schema version")
        graph = cls()
        for record in payload.get("nodes", []):
            graph.add_node(Node.from_dict(record))
        for record in payload.get("edges", []):
            graph.add_edge(Edge.from_dict(record))
        return graph


def build_graph(nodes: list[Node], edges: list[Edge]) -> EvidenceGraph:
    """Assemble a graph from already-validated records."""

    graph = EvidenceGraph()
    for node in nodes:
        graph.add_node(node)
    for edge in edges:
        graph.add_edge(edge)
    return graph


def write_snapshot(graph: EvidenceGraph, path: Path | str) -> str:
    """Write canonical JSON and return its SHA-256 digest."""

    import hashlib

    payload = json.dumps(graph.to_dict(), ensure_ascii=False, indent=2, sort_keys=True)
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(payload + "\n", encoding="utf-8")
    return hashlib.sha256((payload + "\n").encode("utf-8")).hexdigest()


def load_snapshot(path: Path | str) -> EvidenceGraph:
    with Path(path).open(encoding="utf-8") as stream:
        return EvidenceGraph.from_dict(json.load(stream))
