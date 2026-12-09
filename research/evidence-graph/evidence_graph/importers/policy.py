"""Importer for the hospital AI boundary policy and the segmentation service routes."""

from __future__ import annotations

import re
from pathlib import Path

from evidence_graph.graph import Edge, EdgeType, Node, NodeType
from evidence_graph.importers._common import (
    ImportResult,
    RepoContext,
)
from evidence_graph.schema import GraphBuildError

POLICY = "docs/hospital-ai-boundary-policy.md"
SEGMENTATION_API = "segmentation-service/API.md"
GATEWAY_API = "docs/api-reference.md"

_HEADING = re.compile(r"^(#{2,4})\s+(.+?)\s*$")
_ROUTE_ROW = re.compile(r"^\|\s*(GET|POST|PUT|PATCH|DELETE)\s*\|\s*`([^`]+)`\s*\|")
# The research RPC is deliberately absent from the route table and the OpenAPI
# document, so it is picked up from prose instead.
_INLINE_ROUTE = re.compile(r"`(GET|POST|PUT|PATCH|DELETE) (/api/v1/\S+?)`")

# Policy section -> the routes it actually governs. Anything not listed here is not
# claimed as constrained, so declarative docs cannot look like enforced coverage.
POLICY_TARGETS: dict[str, tuple[tuple[str, str], ...]] = {
    "2.4": (
        ("POST", "/api/v1/research/segment"),
        ("GET", "/api/v1/models/current"),
    ),
    "4.3": (("POST", "/api/v1/segment"),),
    "4.4": (
        ("POST", "/api/v1/segment"),
        ("POST", "/api/v1/segment/batch"),
        ("POST", "/api/v1/research/segment"),
    ),
}


def import_policy(context: RepoContext) -> ImportResult:
    """Index policy sections and the service routes they constrain."""

    nodes: list[Node] = []
    edges: list[Edge] = []
    notes: dict[str, object] = {}

    policy_target = context.optional(POLICY)
    section_lines: dict[str, int] = {}
    if policy_target is None:
        notes["policy_sections"] = 0
        notes["policy_note"] = "boundary policy is missing"
    else:
        section_nodes, section_lines = _policy_sections(context, policy_target)
        nodes.extend(section_nodes)
        notes["policy_sections"] = len(section_nodes)

    endpoints = _service_endpoints(context)
    nodes.extend(endpoints)
    notes["service_endpoints"] = len(endpoints)
    endpoint_ids = {node.id for node in endpoints}
    constrained: list[str] = []
    if policy_target is not None:
        for section, targets in POLICY_TARGETS.items():
            line = section_lines.get(section)
            if line is None:
                continue
            for method, path in targets:
                endpoint_id = f"endpoint:segmentation-service:{method}:{path}"
                if endpoint_id not in endpoint_ids:
                    continue
                edges.append(
                    Edge(
                        source_id=f"policy:{section}",
                        target_id=endpoint_id,
                        relation=EdgeType.CONSTRAINS,
                        source=context.ref(POLICY, f"line:{line}"),
                    )
                )
                constrained.append(f"{section} -> {method} {path}")
    notes["policy_constraint_edges"] = len(constrained)
    return ImportResult(nodes=nodes, edges=edges, notes=notes)


def _policy_sections(context: RepoContext, target: Path) -> tuple[list[Node], dict[str, int]]:
    nodes: list[Node] = []
    section_lines: dict[str, int] = {}
    current: tuple[str, str, int] | None = None
    summary_lines: list[str] = []

    def flush() -> None:
        if current is None:
            return
        section_id, title, line_number = current
        section_lines[section_id] = line_number
        summary = " ".join(summary_lines).strip()
        nodes.append(
            context.node(
                node_id=f"policy:{section_id}",
                node_type=NodeType.POLICY_RULE,
                label=f"{section_id} {title}",
                attributes={
                    "rule_id": section_id,
                    "title": title,
                    "summary": summary[:200] if summary else None,
                    "section": section_id,
                },
                relative=POLICY,
                anchor=f"line:{line_number}",
            )
        )

    for line_number, line in enumerate(target.read_text(encoding="utf-8").splitlines(), start=1):
        heading = _HEADING.match(line)
        if heading:
            flush()
            title = heading.group(2).strip()
            section_id = title.split(" ")[0].rstrip(".")
            current = (section_id, title, line_number)
            summary_lines = []
            continue
        if current is None:
            continue
        stripped = line.strip()
        if not stripped or stripped.startswith(("```", "|", ">", "###")):
            continue
        if stripped.startswith(("- ", "* ")):
            summary_lines.append(stripped[2:].strip())
    flush()
    if not nodes:
        raise GraphBuildError(f"{POLICY} has no parsable sections")
    return nodes, section_lines


def _service_endpoints(context: RepoContext) -> list[Node]:
    nodes: list[Node] = []
    seen: set[str] = set()
    target = context.optional(SEGMENTATION_API)
    if target is None:
        return nodes
    service = "segmentation-service"
    for line_number, line in enumerate(target.read_text(encoding="utf-8").splitlines(), start=1):
        match = _ROUTE_ROW.match(line)
        if match is None:
            match = _INLINE_ROUTE.search(line)
            if match is None:
                continue
        method, path = match.groups()
        node_id = f"endpoint:{service}:{method}:{path}"
        if node_id in seen:
            continue
        seen.add(node_id)
        nodes.append(
            context.node(
                node_id=node_id,
                node_type=NodeType.SERVICE_ENDPOINT,
                label=f"{method} {path}",
                attributes={
                    "method": method,
                    "path": path,
                    "service": service,
                    "gated_by_policy": path.startswith("/api/v1/research"),
                },
                relative=SEGMENTATION_API,
                anchor=f"line:{line_number}",
            )
        )
    return nodes
