"""Importer for the frozen BUS-BRA MoE research evaluation (E0–E3 × 3 seeds).

Only aggregate frozen records are read. The per-image NPZ cache that once backed
them was lost with a deleted worktree; the importer records that as
``evidence_status`` so the audit graph shows which numbers are still reproducible
from files on disk and which are summary-only.
"""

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

RUN_ROOT = ".data/moe-unet/runs/busbra-controlled-v1"
SUMMARY = f"{RUN_ROOT}/evaluation-raw-bfs-v1/report/summary.json"
TRAINING = f"{RUN_ROOT}/training-validation-summary.json"
TRAINING_SUMMARY = f"{RUN_ROOT}/training-summary.md"
PREP = ".data/moe-unet/prepared-busbra/preparation-summary.json"
SEALED = f"{RUN_ROOT}/sealed-evaluation-complete.json"
FROZEN = f"{RUN_ROOT}/frozen-protocol.json"
MECHANISM = f"{RUN_ROOT}/mechanism-intervention-v1/report/tables/segmentation-fixed-three-seed.csv"

_SPLIT_COUNTS = {
    "train": "train",
    "val": "val",
    "test": "test",
}


def import_moe_evidence(context: RepoContext) -> ImportResult:
    """Index BUS-BRA splits, the 12 frozen runs and their sealed evaluations."""

    if context.optional(SUMMARY) is None:
        return empty_result(moe=True, moe_note="frozen evaluation summary is missing")
    summary = _load(SUMMARY, context)
    prep = _load(PREP, context)
    frozen = _load(FROZEN, context)
    nodes: list[Node] = []
    edges: list[Edge] = []
    manifest_sha = str(frozen.get("manifest_sha256") or prep.get("manifest_sha256") or "")
    if not manifest_sha:
        raise GraphBuildError("frozen protocol and preparation summary both lack manifest_sha256")

    nodes.extend(_busbra_splits(context, prep, manifest_sha))
    nodes.extend(_runs_and_evaluations(context, summary, manifest_sha, edges))

    notes: dict[str, Any] = {
        "moe_runs": len(summary.get("runs", [])),
        "moe_evidence_status": _evidence_status(context),
        "moe_sealed_selection_sha256": _sealed_selection(context),
        "moe_frozen_source_sha256": frozen.get("source_sha256"),
        "moe_mechanism_table_present": context.optional(MECHANISM) is not None,
        "moe_training_summary_present": context.optional(TRAINING_SUMMARY) is not None,
    }
    return ImportResult(nodes=nodes, edges=edges, notes=notes)


def _busbra_splits(context: RepoContext, prep: dict[str, Any], manifest_sha: str) -> list[Node]:
    counts = prep.get("counts") or {}
    nodes: list[Node] = []
    for split_name, count_key in _SPLIT_COUNTS.items():
        entry = counts.get(count_key) or {}
        images = entry.get("images")
        cases = entry.get("cases")
        if not isinstance(images, int):
            raise GraphBuildError(f"preparation summary has no image count for {split_name}")
        nodes.append(
            context.node(
                node_id=f"split:BUS-BRA:{split_name}:{manifest_sha[:16]}",
                node_type=NodeType.DATASET_SPLIT,
                label=f"BUS-BRA {split_name} split",
                attributes={
                    "dataset": "BUS-BRA",
                    "split": split_name,
                    "image_count": images,
                    "case_count": cases,
                    "manifest_sha256": manifest_sha,
                    "split_unit": prep.get("split_unit"),
                    "seed": prep.get("split_seed"),
                },
                relative=PREP,
                anchor=pointer_anchor("counts", count_key, "images"),
            )
        )
    return nodes


def _runs_and_evaluations(
    context: RepoContext,
    summary: dict[str, Any],
    manifest_sha: str,
    edges: list[Edge],
) -> list[Node]:
    test_split_id = f"split:BUS-BRA:test:{manifest_sha[:16]}"
    nodes: list[Node] = []
    for run in summary.get("runs", []):
        experiment = str(run["experiment"])
        seed = int(run["seed"])
        run_id = f"run:{experiment}-seed{seed}"
        training = run.get("training") or {}
        nodes.append(
            context.node(
                node_id=run_id,
                node_type=NodeType.TRAINING_RUN,
                label=f"BUS-BRA {experiment} seed {seed}",
                attributes={
                    "run_id": f"{experiment}-seed{seed}",
                    "dataset": "BUS-BRA",
                    "seed": seed,
                    "epochs": run.get("trained_epochs"),
                    "best_epoch": run.get("best_epoch"),
                    "validation_macro_dice": _val_dice(training),
                    "status": "completed",
                },
                relative=SUMMARY,
                anchor=pointer_anchor("runs", _run_index(summary, run_id)),
            )
        )
        edges.append(
            context.edge(
                run_id, test_split_id, EdgeType.EVALUATED_ON, SUMMARY, pointer_anchor("runs")
            )
        )
        for variant_name, variant in (run.get("test") or {}).get("variants", {}).items():
            evaluation_id = f"eval:{experiment}-seed{seed}:{variant_name}"
            nodes.append(
                context.node(
                    node_id=evaluation_id,
                    node_type=NodeType.EVALUATION,
                    label=f"{experiment} seed {seed} {variant_name}",
                    attributes={
                        "evaluation_id": f"{experiment}-seed{seed}-{variant_name}",
                        "split": "test",
                        "variant": variant_name,
                        "image_count": variant.get("image_count"),
                        "macro_dice": variant.get("macro_dice"),
                        "macro_iou": variant.get("macro_iou"),
                        "macro_precision": variant.get("macro_precision"),
                        "macro_recall": variant.get("macro_recall"),
                        "hd95_px_finite_only": variant.get("macro_hd95_px"),
                        "empty_gt_false_positive_rate": variant.get("empty_gt_false_positive_rate"),
                        "empty_gt_false_positives": variant.get("empty_gt_false_positive_count"),
                        "sealed": True,
                    },
                    relative=SUMMARY,
                    anchor=pointer_anchor(
                        "runs", _run_index(summary, run_id), "test", "variants", variant_name
                    ),
                )
            )
            edges.append(
                context.edge(
                    run_id, evaluation_id, EdgeType.HAS_EVALUATION, SUMMARY,
                    pointer_anchor("runs"),
                )
            )
    return nodes


def _evidence_status(context: RepoContext) -> dict[str, bool]:
    return {
        "frozen_summary_present": context.optional(SUMMARY) is not None,
        "training_summary_present": context.optional(TRAINING) is not None,
        "checkpoint_files_present": False,
        "per_image_npz_present": False,
        "post_evaluation_audit_present": False,
        "e3_bundle_manifest_present": False,
    }


def _sealed_selection(context: RepoContext) -> str | None:
    target = context.optional(SEALED)
    if target is None:
        return None
    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None
    value = payload.get("selection_sha256")
    return str(value) if value else None


def _run_index(summary: dict[str, Any], run_id: str) -> int:
    for index, run in enumerate(summary.get("runs", [])):
        if f"run:{run['experiment']}-seed{run['seed']}" == run_id:
            return index
    raise GraphBuildError(f"run {run_id!r} vanished from the summary while indexing")


def _val_dice(training: dict[str, Any]) -> float | None:
    value = training.get("best_val_raw_macro_dice")
    return float(value) if isinstance(value, (int, float)) else None


def _load(relative: str, context: RepoContext) -> dict[str, Any]:
    target: Path = context.path(relative)
    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise GraphBuildError(f"{relative} is not valid JSON: {error}") from error
    if not isinstance(payload, dict):
        raise GraphBuildError(f"{relative} must contain a JSON object")
    return payload
