"""Importer for BUSI coursework evidence: curation, frozen BFS selection and results."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from evidence_graph.graph import Edge, EdgeType, Node, NodeType
from evidence_graph.importers._common import (
    ImportResult,
    RepoContext,
    empty_result,
    pointer_anchor,
)
from evidence_graph.schema import GraphBuildError

CURATION = "segmentation-service/var/coursework/curated-v1/curation.json"
SELECTION = "segmentation-service/var/coursework/validation-selection.json"
RESULTS = "segmentation-service/var/coursework/results/summary.json"


def import_busi_evidence(context: RepoContext) -> ImportResult:
    """Index BUSI curation, the frozen BFS selection and sealed test results."""

    if context.optional(RESULTS) is None:
        return empty_result(busi=True, busi_note="BUSI results summary is missing")
    nodes: list[Node] = []
    edges: list[Edge] = []
    notes: dict[str, Any] = {}

    curation = _load_optional(context, CURATION)
    if curation is not None:
        nodes.append(
            context.node(
                node_id="dataset:BUSI:curation",
                node_type=NodeType.DATASET_SPLIT,
                label="BUSI curated dataset",
                attributes={
                    "dataset": "BUSI",
                    "split": "curated",
                    "image_count": curation.get("curated_images"),
                    "excluded_groups": len(curation.get("excluded_ids") or []),
                    "patient_independence_verified": curation.get("patient_independence_verified"),
                },
                relative=CURATION,
                anchor=pointer_anchor("curated_images"),
            )
        )
        notes["busi_curated_images"] = curation.get("curated_images")
        notes["busi_excluded_groups"] = len(curation.get("excluded_ids") or [])

    selection = _load_optional(context, SELECTION)
    selected_run = selection.get("selected_run") if selection else None
    if selection is not None:
        notes["busi_selection_sha256"] = context.digest(SELECTION)
        notes["busi_min_region_pixels"] = selection.get("min_region_pixels")
        notes["busi_selected_run"] = selected_run

    results = _load(RESULTS, context)
    for index, row in enumerate(results.get("rows", [])):
        method = str(row.get("method", "")).strip()
        if not method:
            raise GraphBuildError(f"{RESULTS} row {index} has no method label")
        evaluation_id = f"eval:BUSI:{_slug(method)}"
        nodes.append(
            context.node(
                node_id=evaluation_id,
                node_type=NodeType.EVALUATION,
                label=f"BUSI test: {method}",
                attributes={
                    "evaluation_id": f"BUSI-{_slug(method)}",
                    "split": "test",
                    "variant": method,
                    "image_count": row.get("images"),
                    "macro_dice": row.get("macro_dice"),
                    "macro_iou": row.get("macro_iou"),
                    "empty_gt_false_positive_rate": row.get("empty_gt_false_positive_rate"),
                    "empty_gt_false_positives": row.get("empty_gt_false_positives"),
                    "sealed": True,
                },
                relative=RESULTS,
                anchor=pointer_anchor("rows", index),
            )
        )
        if selected_run:
            edges.append(
                context.edge(
                    f"run:busi-{selected_run}",
                    evaluation_id,
                    EdgeType.HAS_EVALUATION,
                    RESULTS,
                    pointer_anchor("rows", index),
                )
            )
    notes["busi_test_rows"] = len(results.get("rows", []))
    return ImportResult(nodes=nodes, edges=edges, notes=notes)


def _load_optional(context: RepoContext, relative: str) -> dict[str, Any] | None:
    target = context.optional(relative)
    if target is None:
        return None
    payload = _parse(target, relative)
    return payload


def _load(relative: str, context: RepoContext) -> dict[str, Any]:
    return _parse(context.path(relative), relative)


def _parse(target: Path, relative: str) -> dict[str, Any]:
    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise GraphBuildError(f"{relative} is not valid JSON: {error}") from error
    if not isinstance(payload, dict):
        raise GraphBuildError(f"{relative} must contain a JSON object")
    return payload


def _slug(value: str) -> str:
    cleaned = "".join(character if character.isalnum() else "-" for character in value.lower())
    return cleaned.strip("-")
