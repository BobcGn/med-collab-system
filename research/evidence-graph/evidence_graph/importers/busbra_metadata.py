"""Importer for the BUS-BRA dataset metadata (aggregate counts only).

Pathology and BIRADS labels from ``bus_data.csv`` are reduced to dataset-level
counts. No per-case label node is created, so the graph cannot be read as a
diagnosis or case-labelling index.
"""

from __future__ import annotations

import csv
from collections import Counter
from pathlib import Path

from evidence_graph.graph import Node, NodeType
from evidence_graph.importers._common import ImportResult, RepoContext, empty_result
from evidence_graph.schema import GraphBuildError

BUS_DATA = "BUSBRA/bus_data.csv"
FOLD_FILES = ("BUSBRA/5-fold-cv.csv", "BUSBRA/10-fold-cv.csv")


def import_busbra_metadata(context: RepoContext) -> ImportResult:
    """Index the BUS-BRA dataset as one aggregate dataset node."""

    target = context.optional(BUS_DATA)
    if target is None:
        return empty_result(busbra=False, busbra_note="BUS-BRA metadata is not present")
    images, cases, pathology = _aggregate(target)
    dataset_sha = context.digest(BUS_DATA)
    nodes: list[Node] = [
        context.node(
            node_id=f"dataset:BUS-BRA:{dataset_sha[:16]}",
            node_type=NodeType.DATASET_SPLIT,
            label="BUS-BRA dataset",
            attributes={
                "dataset": "BUS-BRA",
                "split": "all",
                "image_count": images,
                "case_count": cases,
                "manifest_sha256": dataset_sha,
            },
            relative=BUS_DATA,
            anchor="row:1",
        )
    ]
    notes: dict[str, object] = {
        "busbra_images": images,
        "busbra_cases": cases,
        "busbra_pathology_counts": dict(sorted(pathology.items())),
        "busbra_fold_files": [
            relative for relative in FOLD_FILES if context.optional(relative) is not None
        ],
    }
    return ImportResult(nodes=nodes, edges=[], notes=notes)


def _aggregate(target: Path) -> tuple[int, int, Counter[str]]:
    with target.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames is None:
            raise GraphBuildError(f"{BUS_DATA} has no header row")
        missing = {"ID", "Case", "Pathology"} - set(reader.fieldnames)
        if missing:
            raise GraphBuildError(f"{BUS_DATA} is missing columns {sorted(missing)}")
        images = 0
        cases: set[str] = set()
        pathology: Counter[str] = Counter()
        for row in reader:
            images += 1
            cases.add(row["Case"])
            pathology[row["Pathology"]] += 1
    if images == 0:
        raise GraphBuildError(f"{BUS_DATA} contains no records")
    return images, len(cases), pathology
