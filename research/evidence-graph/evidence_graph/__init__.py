"""Evidence provenance graph for medical imaging research artifacts.

The package builds a read-only, reproducible index over provenance records that
already exist in the repository (model bundles, frozen evaluation summaries,
claims, policy text). It never becomes a second source of truth: every node and
edge carries a :class:`~evidence_graph.provenance.SourceRef` pointing at the
file, anchor and SHA-256 that the fact comes from.
"""

from evidence_graph.graph import (
    Edge,
    EvidenceGraph,
    GraphBuildError,
    Node,
    build_graph,
    load_snapshot,
    write_snapshot,
)
from evidence_graph.provenance import SourceRef, file_sha256
from evidence_graph.schema import (
    FORBIDDEN_RELATIONS,
    PII_FIELDS,
    EdgeType,
    NodeType,
    attr_allowed,
    validate_edge_type,
)

__all__ = [
    "FORBIDDEN_RELATIONS",
    "PII_FIELDS",
    "Edge",
    "EdgeType",
    "EvidenceGraph",
    "GraphBuildError",
    "Node",
    "NodeType",
    "SourceRef",
    "attr_allowed",
    "build_graph",
    "file_sha256",
    "load_snapshot",
    "validate_edge_type",
    "write_snapshot",
]
