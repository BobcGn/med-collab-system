"""Importer for the claim–evidence matrix in ``research/moe-unet/report/claims.md``.

Claims stay authoritative in ``claims.md``. The graph stores only the claim id, a
single-sentence machine summary, a line anchor, and ``EvidenceFile`` nodes for the
files the matrix cites. Each cited file is checked against the filesystem, so the
graph records presence instead of assuming an artifact exists.
"""

from __future__ import annotations

import re
from pathlib import Path

from evidence_graph.graph import Edge, EdgeType, Node, NodeType
from evidence_graph.importers._common import ImportResult, RepoContext, empty_result
from evidence_graph.schema import CLAIM_SUMMARY_LIMIT, GraphBuildError

CLAIMS = "research/moe-unet/report/claims.md"
CLAIMS_DIR = "research/moe-unet/report"
RUN_ROOT = ".data/moe-unet/runs/busbra-controlled-v1"
SEARCH_ROOTS = (CLAIMS_DIR, "research/moe-unet", RUN_ROOT, ".data/moe-unet")
ROW_PATTERN = re.compile(
    r"^\|\s*(C\d+)\s*\|\s*(.+?)\s*\|\s*(.+?)\s*\|\s*(.+?)\s*\|\s*(.+?)\s*\|\s*$"
)
MECHANISM_TABLE = (
    f"{RUN_ROOT}/mechanism-intervention-v1/report/tables/segmentation-fixed-three-seed.csv"
)
FIGURE_INDEX = f"{CLAIMS_DIR}/course-report-zh.md"
ALIASES: dict[str, tuple[str, ...]] = {
    "机制表": (MECHANISM_TABLE,),
    "分层表": (f"{RUN_ROOT}/evaluation-raw-bfs-v1/report/report.md",),
}
SAME_AS_ABOVE = "同上"


def import_claims(context: RepoContext) -> ImportResult:
    """Index claim rows, their cited files, and SUPPORTED_BY edges."""

    target = context.optional(CLAIMS)
    if target is None:
        return empty_result(claims=0, claims_note="claims.md is missing")
    known = _candidate_files(context)
    nodes: list[Node] = []
    edges: list[Edge] = []
    evidence_ids: set[str] = set()
    unresolved: list[str] = []
    claim_count = 0
    previous_evidence: list[str] = []

    for line_number, line in _claim_lines(target):
        match = ROW_PATTERN.match(line)
        if match is None:
            raise GraphBuildError(f"{CLAIMS}:{line_number} is not a well-formed claim row")
        claim_id, statement, evidence_cell, location, limitations = match.groups()
        claim_count += 1
        claim_node_id = f"claim:{claim_id}"
        nodes.append(
            context.node(
                node_id=claim_node_id,
                node_type=NodeType.CLAIM,
                label=claim_id,
                attributes={"claim_id": claim_id, "summary": _summarize(statement)},
                relative=CLAIMS,
                anchor=f"line:{line_number}",
            )
        )
        resolved = _referenced_files(evidence_cell, known)
        if not resolved and SAME_AS_ABOVE in evidence_cell and previous_evidence:
            resolved = list(previous_evidence)
        if resolved:
            previous_evidence = resolved
        else:
            unresolved.append(f"{claim_id}: {evidence_cell.strip()[:80]}")
        for relative in resolved:
            evidence_id = f"evidence:{relative}"
            if evidence_id not in evidence_ids:
                evidence_ids.add(evidence_id)
                nodes.append(_evidence_node(context, relative))
            edges.append(
                Edge(
                    source_id=claim_node_id,
                    target_id=evidence_id,
                    relation=EdgeType.SUPPORTED_BY,
                    source=context.ref(CLAIMS, f"line:{line_number}"),
                    attributes={"location": location, "limitations": limitations},
                )
            )
    return ImportResult(
        nodes=nodes,
        edges=edges,
        notes={
            "claims": claim_count,
            "claim_edges": len(edges),
            "claim_evidence_files": len(evidence_ids),
            "unresolved_claim_sources": unresolved,
            "claims_path": CLAIMS,
        },
    )


def _evidence_node(context: RepoContext, relative: str) -> Node:
    return context.node(
        node_id=f"evidence:{relative}",
        node_type=NodeType.EVIDENCE_FILE,
        label=relative,
        attributes={"path": relative, "role": "cited_evidence"},
        relative=relative,
        anchor=_first_anchor(relative),
    )


def _claim_lines(target: Path) -> list[tuple[int, str]]:
    rows: list[tuple[int, str]] = []
    for index, line in enumerate(target.read_text(encoding="utf-8").splitlines(), start=1):
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        if stripped.startswith("| ---") or stripped.startswith("| ID "):
            continue
        rows.append((index, stripped))
    if not rows:
        raise GraphBuildError(f"{CLAIMS} has no claim rows")
    return rows


def _summarize(statement: str) -> str:
    """Keep one short phrase; the full statement stays in claims.md."""

    cleaned = statement.strip()
    split_at = cleaned.find("：")
    if split_at > 0:
        cleaned = cleaned[:split_at]
    cleaned = cleaned.rstrip("。；")
    if len(cleaned) <= CLAIM_SUMMARY_LIMIT:
        return cleaned
    return cleaned[: CLAIM_SUMMARY_LIMIT - 1] + "…"


def _referenced_files(cell: str, known: frozenset[str]) -> list[str]:
    found: list[str] = []
    for alias, targets in ALIASES.items():
        if alias in cell:
            for relative in targets:
                if relative in known and relative not in found:
                    found.append(relative)
    for candidate in re.findall(r"`([^`]+)`", cell):
        base = candidate.strip().split(" ")[0].strip("/")
        if not base:
            continue
        for relative in _resolve(base, known):
            if relative not in found:
                found.append(relative)
    return found


def _resolve(base: str, known: frozenset[str]) -> list[str]:
    """Resolve a cited name against the report directory, module root and run root."""

    if base in known:
        return [base]
    for prefix in SEARCH_ROOTS:
        candidate = f"{prefix}/{base}"
        if candidate in known:
            return [candidate]
    return sorted(
        path for path in known if path.startswith(SEARCH_ROOTS) and path.endswith(f"/{base}")
    )


def _candidate_files(context: RepoContext) -> frozenset[str]:
    """Files a claim may cite: report directory, module root and frozen experiment tree."""

    known: set[str] = set()
    for directory in (CLAIMS_DIR, "research/moe-unet"):
        for path in (context.root / directory).glob("*"):
            if path.is_file():
                known.add(str(path.relative_to(context.root)))
    for directory in (RUN_ROOT, ".data/moe-unet/prepared-busbra", ".data/moe-unet"):
        root = context.optional(directory)
        if root is None:
            continue
        for path in root.rglob("*"):
            if path.is_file() and path.suffix in {".md", ".json", ".csv"}:
                known.add(str(path.relative_to(context.root)))
    return frozenset(known)


def _first_anchor(relative: str) -> str:
    return "line:1" if Path(relative).suffix in {".md", ".csv"} else "pointer:/"
