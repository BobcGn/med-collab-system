"""Importer for ``ResearchResult`` records exported from ``metric-service``.

The runtime payload is the JSON form of
``metric-service/src/main/kotlin/research/ResearchResultDto.kt``. Only provenance
fields are indexed; owner, hospital, patient and association fields are rejected
by the schema whitelist, so an export containing them fails the build instead of
silently leaking identity.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from evidence_graph.graph import EdgeType, NodeType
from evidence_graph.importers._common import ImportResult, RepoContext, empty_result
from evidence_graph.schema import GraphBuildError

DEFAULT_EXPORT = ".data/evidence-graph/research-results.json"

# Fields a ResearchResult record may contribute. Anything outside this map is either
# ignored (runtime noise) or must be a known identity field, which is rejected below.
_EXPORTED_MODEL_FIELDS = {
    "architectureId": "architecture_id",
    "experiment": "experiment",
    "seed": "seed",
    "checkpointEpoch": "checkpoint_epoch",
    "checkpointSha256": "checkpoint_sha256",
    "bundleManifestSha256": "bundle_manifest_sha256",
    "trainingSourceSha256": "training_source_sha256",
    "trainingManifestSha256": "training_manifest_sha256",
    "device": "device",
    "dtype": "dtype",
    "minRegionPixels": "min_region_pixels",
    "intendedUse": "intended_use",
}

_IDENTITY_FIELDS = ("ownerId", "hospitalId", "patientId", "patientName", "actorId")

_ARTIFACT_KINDS = frozenset({"mask", "overlay", "result_json"})


def import_research_results(context: RepoContext, relative: str = DEFAULT_EXPORT) -> ImportResult:
    """Index a ``ResearchResult`` array export, if one is present."""

    target = context.optional(relative)
    if target is None:
        return empty_result(
            runtime_records=0, runtime_export=relative, runtime_export_present=False
        )
    records = _load_records(target, relative)
    nodes = []
    edges = []
    referenced_bundles: set[str] = set()
    for index, record in enumerate(records):
        anchor = f"pointer:/{index}"
        result_id = _require_str(record, "id", index)
        _reject_identity(record, result_id)
        model = record.get("model") or {}
        if not isinstance(model, dict):
            raise GraphBuildError(f"ResearchResult {result_id!r} has a non-object model field")
        attributes: dict[str, Any] = {
            "result_id": result_id,
            "created_at": record.get("createdAt"),
            "quality_status": (record.get("qualityGate") or {}).get("status"),
            "image_width": record.get("originalWidth"),
            "image_height": record.get("originalHeight"),
            "source_image_sha256": record.get("sourceImageSha256"),
            "intended_use": record.get("intendedUse"),
            "image_type": record.get("imageType"),
        }
        for exported, mapped in _EXPORTED_MODEL_FIELDS.items():
            if exported in model:
                attributes[mapped] = model[exported]
        nodes.append(
            context.node(
                node_id=f"result:{result_id}",
                node_type=NodeType.RESEARCH_RESULT,
                label=f"Research result {result_id}",
                attributes=attributes,
                relative=relative,
                anchor=anchor,
            )
        )
        for artifact in record.get("artifacts") or []:
            kind = str(artifact.get("kind", ""))
            artifact_id = str(artifact.get("id", ""))
            if not artifact_id or not kind:
                raise GraphBuildError(
                    f"ResearchResult {result_id!r} has an artifact without id or kind"
                )
            artifact_node = f"artifact:{artifact_id}"
            nodes.append(
                context.node(
                    node_id=artifact_node,
                    node_type=NodeType.RESEARCH_ARTIFACT,
                    label=f"{kind} artifact {artifact_id}",
                    attributes={
                        "kind": kind,
                        "mime_type": artifact.get("mimeType"),
                        "sha256": artifact.get("sha256"),
                        "bytes": artifact.get("bytes"),
                        "raster_sha256": artifact.get("rasterSha256"),
                    },
                    relative=relative,
                    anchor=anchor,
                )
            )
            edges.append(
                context.edge(
                    f"result:{result_id}",
                    artifact_node,
                    EdgeType.HAS_ARTIFACT,
                    relative,
                    anchor,
                )
            )
        bundle_sha = model.get("bundleManifestSha256")
        if bundle_sha:
            bundle_id = f"bundle:{bundle_sha}"
            if bundle_id not in referenced_bundles:
                referenced_bundles.add(bundle_id)
                nodes.append(
                    context.node(
                        node_id=bundle_id,
                        node_type=NodeType.MODEL_BUNDLE,
                        label=f"bundle referenced by results only ({bundle_sha[:12]})",
                        attributes={
                            "manifest_sha256": bundle_sha,
                            "intended_use": model.get("intendedUse"),
                            "referenced_only": True,
                            "bundle_path": relative,
                        },
                        relative=relative,
                        anchor=anchor,
                    )
                )
            edges.append(
                context.edge(
                    f"result:{result_id}",
                    bundle_id,
                    EdgeType.PRODUCED_BY,
                    relative,
                    anchor,
                )
            )
    return ImportResult(
        nodes=nodes,
        edges=edges,
        notes={
            "runtime_records": len(records),
            "runtime_export": relative,
            "runtime_export_present": True,
        },
    )


def _load_records(target: Path, relative: str) -> list[dict[str, Any]]:
    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise GraphBuildError(f"{relative} is not valid JSON: {error}") from error
    records = payload.get("results") if isinstance(payload, dict) else payload
    if not isinstance(records, list):
        raise GraphBuildError(f"{relative} must contain a list of ResearchResult objects")
    for index, record in enumerate(records):
        if not isinstance(record, dict):
            raise GraphBuildError(f"{relative} entry {index} is not an object")
    return records


def _require_str(record: dict[str, Any], key: str, index: int) -> str:
    value = record.get(key)
    if not isinstance(value, str) or not value:
        raise GraphBuildError(f"ResearchResult entry {index} is missing string field {key!r}")
    return value


def _reject_identity(record: dict[str, Any], result_id: str) -> None:
    present = [name for name in _IDENTITY_FIELDS if record.get(name) not in (None, "")]
    if present:
        raise GraphBuildError(
            f"ResearchResult {result_id!r} carries identity fields {present}; "
            f"export a sanitized subset without {', '.join(_IDENTITY_FIELDS)}"
        )
