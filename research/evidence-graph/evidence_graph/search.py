"""Audit-oriented search over the evidence graph.

Six strategies, each with explicit, testable semantics:

``find``            inverted keyword index ranked by type weight, then term hits
``filter``          typed attribute conjunction
``neighbors``       bounded BFS with an edge whitelist
``path``            shortest edge path with an edge whitelist
``trace``           forward provenance chain from a result or claim
``impact``          reverse reachability from a bundle / run / manifest hash
``policy-coverage`` nodes constrained by one policy section
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Iterable

from evidence_graph.graph import Edge, EvidenceGraph, Node
from evidence_graph.schema import EdgeType, NodeType

TRACE_RELATIONS: frozenset[EdgeType] = frozenset(
    {
        EdgeType.PRODUCED_BY,
        EdgeType.HAS_ARTIFACT,
        EdgeType.DERIVED_FROM,
        EdgeType.BUILT_FROM,
        EdgeType.TRAINED_ON,
        EdgeType.EVALUATED_ON,
        EdgeType.HAS_EVALUATION,
        EdgeType.SUPPORTED_BY,
        EdgeType.CITES,
        EdgeType.EXPOSED_BY,
        EdgeType.CONSTRAINS,
    }
)

IMPACT_RELATIONS: frozenset[EdgeType] = frozenset(
    {
        EdgeType.HAS_ARTIFACT,
        EdgeType.PRODUCED_BY,
        EdgeType.BUILT_FROM,
        EdgeType.TRAINED_ON,
        EdgeType.EVALUATED_ON,
        EdgeType.HAS_EVALUATION,
        EdgeType.SUPPORTED_BY,
        EdgeType.DERIVED_FROM,
    }
)

# Dataset splits are shared by every run. Traversing *through* them would make all
# runs look interdependent, so impact stops when it reaches a split.
IMPACT_STOP_TYPES = frozenset({NodeType.DATASET_SPLIT})

TYPE_WEIGHT: dict[NodeType, int] = {
    NodeType.RESEARCH_RESULT: 90,
    NodeType.MODEL_BUNDLE: 85,
    NodeType.TRAINING_RUN: 80,
    NodeType.EVALUATION: 70,
    NodeType.DATASET_SPLIT: 65,
    NodeType.RESEARCH_ARTIFACT: 60,
    NodeType.POLICY_RULE: 55,
    NodeType.SERVICE_ENDPOINT: 50,
    NodeType.EVIDENCE_FILE: 45,
    NodeType.CLAIM: 40,
    NodeType.PAPER: 30,
}


@dataclass(frozen=True, slots=True)
class TraceStep:
    """One hop of a provenance chain."""

    node: Node
    edge: Edge | None
    depth: int


@dataclass(frozen=True, slots=True)
class ImpactEntry:
    """A node related to a bundle/run/manifest seed, with hop and direction."""

    node: Node
    edge: Edge
    depth: int
    direction: str


def parse_relations(values: Iterable[str] | None) -> set[EdgeType] | None:
    """Turn CLI relation names into an edge whitelist; ``None`` means no filter."""

    if not values:
        return None
    resolved: set[EdgeType] = set()
    for value in values:
        for part in value.split(","):
            name = part.strip().upper()
            if not name:
                continue
            try:
                resolved.add(EdgeType[name])
            except KeyError as error:
                raise ValueError(f"unknown relation {part!r}") from error
    return resolved or None


def find(graph: EvidenceGraph, query: str, limit: int = 10, node_type: NodeType | None = None):
    """Keyword search over labels, ids and scalar attribute values."""

    terms = [term for term in query.lower().split() if term]
    if not terms:
        raise ValueError("query must contain at least one searchable term")
    scored: list[tuple[int, str, Node]] = []
    for node in graph.nodes:
        if node_type is not None and node.type is not node_type:
            continue
        haystack = _haystack(node)
        hits = sum(1 for term in terms if term in haystack)
        if not hits:
            continue
        score = TYPE_WEIGHT[node.type] * 10 + hits * 100
        if query.lower() in haystack:
            score += 50
        scored.append((score, node.id, node))
    scored.sort(key=lambda item: (-item[0], item[1]))
    return [node for _, _, node in scored[:limit]]


def filter_nodes(
    graph: EvidenceGraph,
    node_type: NodeType | None = None,
    attributes: dict[str, str] | None = None,
) -> list[Node]:
    """Typed attribute conjunction; values compare as strings."""

    wanted = attributes or {}
    found: list[Node] = []
    for node in graph.nodes:
        if node_type is not None and node.type is not node_type:
            continue
        if all(str(node.attributes.get(key)) == value for key, value in wanted.items()):
            found.append(node)
    return found


def neighbors(
    graph: EvidenceGraph,
    node_id: str,
    depth: int = 1,
    relations: set[EdgeType] | None = None,
    direction: str = "out",
) -> list[tuple[Node, int]]:
    pairs = graph.neighbors(node_id, depth, relations, direction)
    return [(graph.node(identifier), distance) for identifier, distance in pairs]


def path(graph: EvidenceGraph, start_id: str, goal_id: str, relations: set[EdgeType] | None = None):
    return graph.shortest_path(start_id, goal_id, relations)


def trace(graph: EvidenceGraph, start_id: str) -> list[TraceStep]:
    """Walk outgoing provenance from a result or claim, breadth first."""

    start = graph.node(start_id)
    if start.type not in {NodeType.RESEARCH_RESULT, NodeType.CLAIM, NodeType.RESEARCH_ARTIFACT}:
        raise ValueError(
            f"trace starts from ResearchResult, ResearchArtifact or Claim, got {start.type.value}"
        )
    steps: list[TraceStep] = [TraceStep(node=start, edge=None, depth=0)]
    seen: set[str] = {start_id}
    frontier: list[tuple[str, int]] = [(start_id, 0)]
    while frontier:
        current, depth = frontier.pop(0)
        for edge in graph.outgoing(current, TRACE_RELATIONS):
            if edge.target_id in seen:
                continue
            seen.add(edge.target_id)
            steps.append(TraceStep(node=graph.node(edge.target_id), edge=edge, depth=depth + 1))
            frontier.append((edge.target_id, depth + 1))
    return steps


def impact(
    graph: EvidenceGraph,
    *,
    bundle_sha: str | None = None,
    run_id: str | None = None,
    manifest_sha: str | None = None,
    depth: int = 3,
) -> list[ImpactEntry]:
    """Everything related to a bundle, run or manifest hash, in either direction.

    ``direction`` on each entry says whether the related node depends on the seed
    (``incoming``: audit asks "what was built from this?") or the seed depends on
    it (``outgoing``: "what does this derive from?").
    """

    seeds = _impact_seeds(graph, bundle_sha=bundle_sha, run_id=run_id, manifest_sha=manifest_sha)
    entries: dict[tuple[str, str], ImpactEntry] = {}
    queue: list[tuple[str, int]] = [(seed, 0) for seed in seeds]
    visited: set[str] = set(seeds)
    while queue:
        current, distance = queue.pop(0)
        if distance >= depth:
            continue
        if graph.node(current).type in IMPACT_STOP_TYPES:
            continue
        steps: list[tuple[Edge, str, str]] = [
            (edge, edge.source_id, "incoming") for edge in graph.incoming(current, IMPACT_RELATIONS)
        ]
        steps.extend(
            (edge, edge.target_id, "outgoing") for edge in graph.outgoing(current, IMPACT_RELATIONS)
        )
        for edge, candidate, direction in sorted(
            steps, key=lambda item: (item[2], item[0].relation.value, item[1])
        ):
            if candidate in visited:
                continue
            visited.add(candidate)
            entry = ImpactEntry(
                node=graph.node(candidate), edge=edge, depth=distance + 1, direction=direction
            )
            entries[(candidate, direction)] = entry
            queue.append((candidate, distance + 1))
    return sorted(entries.values(), key=lambda item: (item.depth, item.direction, item.node.id))


def policy_coverage(graph: EvidenceGraph, rule_id: str) -> list[Node]:
    """Nodes a policy section constrains, directly or transitively."""

    node_id = rule_id if rule_id.startswith("policy:") else f"policy:{rule_id}"
    if not graph.has_node(node_id):
        raise ValueError(f"unknown policy section {rule_id!r}")
    rule = graph.node(node_id)
    if rule.type is not NodeType.POLICY_RULE:
        raise ValueError(f"{node_id} is not a policy rule")
    covered: dict[str, Node] = {}
    queue: list[str] = [rule.id]
    seen: set[str] = {rule.id}
    while queue:
        current = queue.pop(0)
        for edge in graph.outgoing(current, frozenset({EdgeType.CONSTRAINS})):
            if edge.target_id in seen:
                continue
            seen.add(edge.target_id)
            covered[edge.target_id] = graph.node(edge.target_id)
            queue.append(edge.target_id)
    return sorted(covered.values(), key=lambda node: node.id)


def stats_by_type(graph: EvidenceGraph) -> dict[str, int]:
    counts: defaultdict[str, int] = defaultdict(int)
    for node in graph.nodes:
        counts[node.type.value] += 1
    return dict(sorted(counts.items()))


def _impact_seeds(
    graph: EvidenceGraph,
    *,
    bundle_sha: str | None,
    run_id: str | None,
    manifest_sha: str | None,
) -> list[str]:
    seeds: list[str] = []
    if bundle_sha:
        candidate = f"bundle:{bundle_sha}"
        if not graph.has_node(candidate):
            raise KeyError(f"no bundle node with manifest SHA {bundle_sha!r}")
        seeds.append(candidate)
    if run_id:
        candidate = run_id if run_id.startswith("run:") else f"run:{run_id}"
        if not graph.has_node(candidate):
            raise KeyError(f"no run node {run_id!r}")
        seeds.append(candidate)
    if manifest_sha:
        matches = [
            node.id
            for node in graph.nodes
            if node.attributes.get("manifest_sha256") == manifest_sha
        ]
        if not matches:
            raise KeyError(f"no node carries manifest SHA {manifest_sha!r}")
        seeds.extend(matches)
    if not seeds:
        raise ValueError("impact needs --bundle, --run or --manifest")
    return sorted(set(seeds))


def _haystack(node: Node) -> str:
    parts = [node.id, node.label, node.type.value]
    for value in node.attributes.values():
        if isinstance(value, (str, int, float, bool)):
            parts.append(str(value))
        elif isinstance(value, (list, tuple)):
            parts.extend(str(item) for item in value)
    return " ".join(parts).lower()
