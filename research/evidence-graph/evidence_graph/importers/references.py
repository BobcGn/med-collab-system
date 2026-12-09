"""Importer for the report's bibliography (papers cited by the coursework report)."""

from __future__ import annotations

import re

from evidence_graph.graph import Edge, Node, NodeType
from evidence_graph.importers._common import (
    ImportResult,
    RepoContext,
    empty_result,
)
from evidence_graph.schema import GraphBuildError

REPORT = "research/moe-unet/report/course-report-zh.md"

_ENTRY = re.compile(r"^\d+\.\s+(?P<body>.+)$")
_DOI = re.compile(r"(10\.\d{4,9}/[^\s.,;]+)")
_YEAR = re.compile(r"\b(19|20)\d{2}\b")


def import_references(context: RepoContext) -> ImportResult:
    """Index bibliography entries as ``Paper`` nodes, keyed by DOI when present."""

    target = context.optional(REPORT)
    if target is None:
        return empty_result(papers=0, papers_note="course report is missing")
    nodes: list[Node] = []
    edges: list[Edge] = []
    in_bibliography = False
    for line_number, line in enumerate(target.read_text(encoding="utf-8").splitlines(), start=1):
        stripped = line.strip()
        if stripped.startswith("## "):
            in_bibliography = stripped.startswith("## 参考文献")
            continue
        if not in_bibliography:
            continue
        match = _ENTRY.match(stripped)
        if match is None:
            continue
        body = match.group("body")
        title, venue = _split_title(body)
        doi = _extract_doi(body)
        paper_id = f"paper:{doi.lower()}" if doi else f"paper:{_slug(title)}"
        nodes.append(
            context.node(
                node_id=paper_id,
                node_type=NodeType.PAPER,
                label=title,
                attributes={
                    "title": title,
                    "doi": doi,
                    "year": _extract_year(body),
                    "venue": venue,
                },
                relative=REPORT,
                anchor=f"line:{line_number}",
            )
        )
    if not nodes:
        raise GraphBuildError(f"{REPORT} has no parsable bibliography entries")
    return ImportResult(nodes=nodes, edges=edges, notes={"papers": len(nodes)})


def _split_title(body: str) -> tuple[str, str | None]:
    """Split ``Authors. Title. Venue`` into title and venue, best effort."""

    segments = [segment.strip() for segment in re.split(r"\.\s+", body) if segment.strip()]
    if len(segments) >= 3:
        return segments[1].rstrip("."), segments[2].rstrip(".")
    if len(segments) == 2:
        return segments[1].rstrip("."), None
    return body[:120], None


def _extract_doi(body: str) -> str | None:
    match = _DOI.search(body)
    return match.group(1).rstrip(").") if match else None


def _extract_year(body: str) -> int | None:
    match = _YEAR.search(body)
    return int(match.group(0)) if match else None


def _slug(value: str) -> str:
    return "".join(ch if ch.isalnum() else "-" for ch in value.lower()).strip("-")
