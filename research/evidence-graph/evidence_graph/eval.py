"""Gold-question evaluation for the audit search strategies.

The three strategies are fixed here, not tuned on results:

``keyword``   the ``find`` strategy over the question text
``hop1``      one-hop neighbourhood of each entity the question names
``hop2``      two-hop neighbourhood of the same seeds

A question passes when every expected node appears in the strategy's answer.
Both rate and reference validity are reported; ``--write`` records the run.
"""

from __future__ import annotations

import json
import statistics
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from evidence_graph.graph import EvidenceGraph
from evidence_graph.schema import EdgeType
from evidence_graph.search import find, neighbors, parse_relations

STRATEGIES = ("keyword", "hop1", "hop2")
TOP_K = 5


@dataclass(frozen=True, slots=True)
class Question:
    """One gold question with its expected nodes and evidence anchor."""

    question_id: str
    text: str
    seeds: tuple[str, ...]
    expected: tuple[str, ...]
    evidence: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class QuestionResult:
    question: Question
    strategy: str
    answer: tuple[str, ...]
    hit: bool
    elapsed_ms: float


def load_questions(path: Path | str) -> list[Question]:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    raw = payload.get("questions") if isinstance(payload, dict) else payload
    if not isinstance(raw, list) or not raw:
        raise ValueError("questions file must contain a non-empty list")
    questions: list[Question] = []
    for index, entry in enumerate(raw):
        try:
            questions.append(
                Question(
                    question_id=str(entry["id"]),
                    text=str(entry["question"]),
                    seeds=tuple(str(value) for value in entry.get("seeds", [])),
                    expected=tuple(str(value) for value in entry["expected"]),
                    evidence=tuple(str(value) for value in entry.get("evidence", [])),
                )
            )
        except KeyError as error:
            raise ValueError(f"question entry {index} is missing {error.args[0]!r}") from error
    return questions


def run(questions: list[Question], graph: EvidenceGraph) -> list[QuestionResult]:
    results: list[QuestionResult] = []
    for question in questions:
        for strategy in STRATEGIES:
            started = time.perf_counter()
            answer = _answer(strategy, question, graph)
            elapsed = (time.perf_counter() - started) * 1000
            results.append(
                QuestionResult(
                    question=question,
                    strategy=strategy,
                    answer=tuple(answer),
                    hit=all(node_id in answer for node_id in question.expected),
                    elapsed_ms=elapsed,
                )
            )
    return results


def summarize(
    results: list[QuestionResult], graph: EvidenceGraph, repo_root: Path
) -> dict[str, Any]:
    by_strategy: dict[str, Any] = {}
    for strategy in STRATEGIES:
        subset = [result for result in results if result.strategy == strategy]
        hits = [1.0 if result.hit else 0.0 for result in subset]
        by_strategy[strategy] = {
            "questions": len(subset),
            "hit_rate": statistics.fmean(hits) if hits else 0.0,
            "median_latency_ms": statistics.median(
                result.elapsed_ms for result in subset
            )
            if subset
            else 0.0,
            "misses": [
                result.question.question_id
                for result in subset
                if not result.hit
            ],
        }
    references = sorted(
        {
            relative
            for result in results
            for relative in result.question.evidence
        }
    )
    reference_check = [
        {"file": relative, "present": (repo_root / relative).is_file()} for relative in references
    ]
    return {
        "top_k": TOP_K,
        "by_strategy": by_strategy,
        "reference_validity": {
            "checked": len(reference_check),
            "valid": sum(1 for entry in reference_check if entry["present"]),
            "entries": reference_check,
        },
        "graph_stats": graph.stats(),
    }


def _answer(strategy: str, question: Question, graph: EvidenceGraph) -> list[str]:
    if strategy == "keyword":
        return [node.id for node in find(graph, question.text, limit=TOP_K)]
    if strategy in {"hop1", "hop2"}:
        depth = 1 if strategy == "hop1" else 2
        found: list[str] = []
        for seed in question.seeds:
            if not graph.has_node(seed):
                continue
            found.append(seed)
            for node, _ in neighbors(
                graph, seed, depth=depth, relations=_DEFAULT_RELATIONS, direction="both"
            ):
                found.append(node.id)
        return found
    raise ValueError(f"unknown strategy {strategy!r}")


_DEFAULT_RELATIONS = frozenset(
    {
        EdgeType.SUPPORTED_BY,
        EdgeType.CONSTRAINS,
        EdgeType.HAS_ARTIFACT,
        EdgeType.PRODUCED_BY,
        EdgeType.BUILT_FROM,
        EdgeType.HAS_EVALUATION,
        EdgeType.EVALUATED_ON,
        EdgeType.TRAINED_ON,
        EdgeType.CITES,
    }
)


__all__ = [
    "Question",
    "QuestionResult",
    "STRATEGIES",
    "load_questions",
    "parse_relations",
    "run",
    "summarize",
]
