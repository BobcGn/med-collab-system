"""Importer for exported ``unet2d_v1`` model bundles in ``var/coursework``."""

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
from evidence_graph.provenance import file_sha256
from evidence_graph.schema import GraphBuildError

BUNDLE_MANIFESTS = {
    "plain": "segmentation-service/var/coursework/plain/best_model/manifest.json",
    "augmented": "segmentation-service/var/coursework/augmented/best_model/manifest.json",
}

_SPLITS = ("train", "val", "test")


def import_model_bundles(
    context: RepoContext, manifests: dict[str, str] | None = None
) -> ImportResult:
    """Index exportable model bundles, their training runs and BUSI splits."""

    candidates = BUNDLE_MANIFESTS if manifests is None else manifests
    nodes: list[Node] = []
    edges: list[Edge] = []
    created_splits: set[str] = set()
    indexed = 0
    for name, relative in candidates.items():
        target = context.optional(relative)
        if target is None:
            continue
        payload = _load_manifest(target, relative)
        training = payload.get("training")
        if not isinstance(training, dict) or not training:
            raise GraphBuildError(f"{relative} is missing the training provenance block")
        manifest_sha = file_sha256(target)
        bundle_id = f"bundle:{manifest_sha}"
        run_id = f"run:busi-{name}"
        config = payload.get("model_config") or {}
        weights = payload.get("weights") or {}

        nodes.append(
            context.node(
                node_id=bundle_id,
                node_type=NodeType.MODEL_BUNDLE,
                label=f"{payload.get('architecture', 'bundle')} ({name})",
                attributes={
                    "architecture": payload.get("architecture"),
                    "manifest_sha256": manifest_sha,
                    "weights_sha256": weights.get("sha256"),
                    "weights_file": weights.get("file"),
                    "threshold": payload.get("threshold"),
                    "base_channels": config.get("base_channels"),
                    "input_height": config.get("input_height"),
                    "input_width": config.get("input_width"),
                    "intended_use": payload.get("intended_use"),
                    "supported_image_types": _join(config.get("supported_image_types")),
                    "bundle_path": relative,
                },
                relative=relative,
                anchor=pointer_anchor("architecture"),
            )
        )
        nodes.append(
            context.node(
                node_id=run_id,
                node_type=NodeType.TRAINING_RUN,
                label=f"BUSI {name} training run",
                attributes={
                    "run_id": f"busi-{name}",
                    "dataset": "BUSI",
                    "seed": training.get("seed"),
                    "epochs": training.get("epoch"),
                    "best_epoch": training.get("epoch"),
                    "augmentation": name == "augmented",
                    "device": training.get("device"),
                    "precision": training.get("precision"),
                    "validation_macro_dice": _validation_dice(training),
                    "status": "completed",
                },
                relative=relative,
                anchor=pointer_anchor("training", "epoch"),
            )
        )
        edges.append(
            context.edge(
                bundle_id, run_id, EdgeType.BUILT_FROM, relative, pointer_anchor("training")
            )
        )
        nodes.extend(
            _split_nodes(context, relative, training, run_id, edges, created_splits)
        )
        indexed += 1

    if not indexed:
        return empty_result(bundles=0, bundle_note="no model bundle manifests found")
    return ImportResult(nodes=nodes, edges=edges, notes={"bundles": indexed})


def _split_nodes(
    context: RepoContext,
    relative: str,
    training: dict[str, Any],
    run_id: str,
    edges: list[Edge],
    created_splits: set[str],
) -> list[Node]:
    """Create BUSI split nodes once, and link every run to all of them."""

    manifest_sha = training.get("manifest_sha256")
    if not manifest_sha:
        raise GraphBuildError(f"{relative} training block is missing manifest_sha256")
    split_ids = training.get("split_ids") or {}
    split_counts = training.get("split_counts") or {}
    anchor = pointer_anchor("training", "split_counts")
    nodes: list[Node] = []
    for split_name in _SPLITS:
        image_count = split_counts.get(split_name)
        if image_count is None:
            image_count = len(split_ids.get(split_name, []))
        if not isinstance(image_count, int):
            raise GraphBuildError(f"{relative} has no usable {split_name} count")
        split_id = f"split:BUSI:{split_name}:{manifest_sha[:16]}"
        if split_id not in created_splits:
            created_splits.add(split_id)
            nodes.append(
                context.node(
                    node_id=split_id,
                    node_type=NodeType.DATASET_SPLIT,
                    label=f"BUSI {split_name} split",
                    attributes={
                        "dataset": "BUSI",
                        "split": split_name,
                        "image_count": image_count,
                        "manifest_sha256": manifest_sha,
                        "dataset_sha256": training.get("dataset_sha256"),
                        "split_unit": "duplicate_group",
                        "seed": training.get("seed"),
                        "patient_independence_verified": training.get(
                            "patient_independence_verified"
                        ),
                    },
                    relative=relative,
                    anchor=anchor,
                )
            )
        edges.append(context.edge(run_id, split_id, EdgeType.TRAINED_ON, relative, anchor))
    return nodes


def _load_manifest(target: Path, relative: str) -> dict[str, Any]:
    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise GraphBuildError(f"{relative} is not valid JSON: {error}") from error
    if not isinstance(payload, dict):
        raise GraphBuildError(f"{relative} must contain a JSON object")
    return payload


def _validation_dice(training: dict[str, Any]) -> float | None:
    metrics = training.get("validation_metrics") or {}
    value = metrics.get("dice") if isinstance(metrics, dict) else None
    return float(value) if isinstance(value, (int, float)) else None


def _join(value: Any) -> str | None:
    if isinstance(value, list) and value:
        return ",".join(str(item) for item in value)
    return None
