"""Graph vocabulary: node types, relation types, attribute whitelists and red lines.

Everything in this module is a hard constraint checked at build time. The point is
that the graph can only ever describe *research* provenance: identity fields are
rejected outright and clinical conclusions are not representable at all.
"""

from __future__ import annotations

from enum import StrEnum

from evidence_graph.provenance import SourceRef


class NodeType(StrEnum):
    """Research-chain node types. Clinical records are deliberately absent."""

    RESEARCH_RESULT = "ResearchResult"
    RESEARCH_ARTIFACT = "ResearchArtifact"
    MODEL_BUNDLE = "ModelBundle"
    TRAINING_RUN = "TrainingRun"
    DATASET_SPLIT = "DatasetSplit"
    EVALUATION = "Evaluation"
    POLICY_RULE = "PolicyRule"
    SERVICE_ENDPOINT = "ServiceEndpoint"
    EVIDENCE_FILE = "EvidenceFile"
    CLAIM = "Claim"
    PAPER = "Paper"


class EdgeType(StrEnum):
    """Relations that carry provenance direction."""

    PRODUCED_BY = "PRODUCED_BY"
    HAS_ARTIFACT = "HAS_ARTIFACT"
    DERIVED_FROM = "DERIVED_FROM"
    BUILT_FROM = "BUILT_FROM"
    TRAINED_ON = "TRAINED_ON"
    EVALUATED_ON = "EVALUATED_ON"
    HAS_EVALUATION = "HAS_EVALUATION"
    CONSTRAINS = "CONSTRAINS"
    SUPPORTED_BY = "SUPPORTED_BY"
    CITES = "CITES"
    EXPOSED_BY = "EXPOSED_BY"


FORBIDDEN_RELATIONS: frozenset[str] = frozenset(
    {
        "DIAGNOSIS",
        "DIAGNOSES",
        "RISK",
        "RISK_ASSESSMENT",
        "MALIGNANCY",
        "MALIGNANCY_PREDICTION",
        "TREATMENT",
        "TREATMENT_ADVICE",
        "PATIENT_HAS",
        "PATIENT_RECORD",
        "HAS_DIAGNOSIS",
    }
)

PII_FIELDS: frozenset[str] = frozenset(
    {
        "ownerId",
        "owner_id",
        "hospitalId",
        "hospital_id",
        "patientId",
        "patient_id",
        "patientName",
        "patient_name",
        "uploaderId",
        "uploader_id",
        "actorId",
        "actor_id",
        "sourceName",
    }
)

ATTRIBUTE_WHITELIST: dict[NodeType, frozenset[str]] = {
    NodeType.RESEARCH_RESULT: frozenset(
        {
            "result_id",
            "created_at",
            "quality_status",
            "image_width",
            "image_height",
            "source_image_sha256",
            "architecture_id",
            "experiment",
            "seed",
            "checkpoint_epoch",
            "checkpoint_sha256",
            "bundle_manifest_sha256",
            "training_source_sha256",
            "training_manifest_sha256",
            "device",
            "dtype",
            "min_region_pixels",
            "intended_use",
            "image_type",
        }
    ),
    NodeType.RESEARCH_ARTIFACT: frozenset(
        {"kind", "mime_type", "sha256", "bytes", "raster_sha256"}
    ),
    NodeType.MODEL_BUNDLE: frozenset(
        {
            "architecture",
            "manifest_sha256",
            "weights_sha256",
            "weights_file",
            "threshold",
            "base_channels",
            "input_height",
            "input_width",
            "intended_use",
            "supported_image_types",
            "bundle_path",
            "referenced_only",
        }
    ),
    NodeType.TRAINING_RUN: frozenset(
        {
            "run_id",
            "dataset",
            "seed",
            "epochs",
            "best_epoch",
            "augmentation",
            "device",
            "precision",
            "validation_macro_dice",
            "training_wall_seconds",
            "parameters",
            "status",
        }
    ),
    NodeType.DATASET_SPLIT: frozenset(
        {
            "dataset",
            "split",
            "image_count",
            "case_count",
            "manifest_sha256",
            "dataset_sha256",
            "split_unit",
            "seed",
            "positive_images",
            "empty_gt_images",
            "excluded_groups",
            "patient_independence_verified",
        }
    ),
    NodeType.EVALUATION: frozenset(
        {
            "evaluation_id",
            "split",
            "variant",
            "image_count",
            "macro_dice",
            "macro_iou",
            "macro_precision",
            "macro_recall",
            "hd95_px_finite_only",
            "empty_gt_false_positive_rate",
            "empty_gt_false_positives",
            "sealed",
        }
    ),
    NodeType.POLICY_RULE: frozenset({"rule_id", "title", "summary", "section"}),
    NodeType.SERVICE_ENDPOINT: frozenset(
        {"method", "path", "service", "summary", "gated_by_policy"}
    ),
    NodeType.EVIDENCE_FILE: frozenset({"path", "role", "present"}),
    NodeType.CLAIM: frozenset({"claim_id", "summary"}),
    NodeType.PAPER: frozenset({"title", "doi", "year", "venue"}),
}

CLAIM_SUMMARY_LIMIT = 120


class GraphBuildError(ValueError):
    """Raised when a record cannot be represented without breaking the contract."""


def attr_allowed(node_type: NodeType, key: str) -> bool:
    """Return whether ``key`` may appear on a node of ``node_type``."""

    if key in PII_FIELDS:
        return False
    return key in ATTRIBUTE_WHITELIST[node_type]


def validate_node_attributes(node_type: NodeType, attributes: dict[str, object]) -> None:
    """Reject unknown or identity attributes instead of silently indexing them."""

    for key in attributes:
        if key in PII_FIELDS:
            raise GraphBuildError(
                f"{node_type.value} node may not carry identity field {key!r}; "
                "the evidence graph indexes research provenance only"
            )
        if not attr_allowed(node_type, key):
            raise GraphBuildError(
                f"{node_type.value} node has attribute {key!r} outside the whitelist"
            )
    if node_type is NodeType.CLAIM:
        summary = attributes.get("summary")
        if isinstance(summary, str) and len(summary) > CLAIM_SUMMARY_LIMIT:
            raise GraphBuildError(
                f"Claim summary must stay under {CLAIM_SUMMARY_LIMIT} characters; "
                "long-form claims belong in claims.md"
            )


def validate_edge_type(relation: str) -> EdgeType:
    """Reject forbidden or unknown relations, including case variants."""

    normalized = relation.strip().upper()
    if normalized in FORBIDDEN_RELATIONS:
        raise GraphBuildError(
            f"relation {relation!r} is forbidden: the graph carries no diagnosis, risk, "
            "malignancy, treatment or patient relations"
        )
    try:
        return EdgeType[normalized]
    except KeyError as error:
        raise GraphBuildError(f"unknown relation {relation!r}") from error


def require_source(node_type: NodeType, source: SourceRef | None) -> SourceRef:
    """Every node and edge needs provenance; a missing source aborts the build."""

    if source is None:
        raise GraphBuildError(f"{node_type.value} record is missing a SourceRef")
    return source
