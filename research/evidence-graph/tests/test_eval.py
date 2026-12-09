"""Evaluation harness behaviour on the synthetic fixture."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from evidence_graph.build import build
from evidence_graph.eval import STRATEGIES, load_questions, run, summarize


@pytest.fixture
def questions_file(tmp_path: Path) -> Path:
    payload = {
        "questions": [
            {
                "id": "T1",
                "question": "C1 测试结论",
                "seeds": ["claim:C1"],
                "expected": ["claim:C1"],
                "evidence": ["research/moe-unet/report/claims.md"],
            },
            {
                "id": "T2",
                "question": "E3 seed42 的评测",
                "seeds": ["run:E3-seed42"],
                "expected": ["eval:E3-seed42:raw"],
                "evidence": [
                    ".data/moe-unet/runs/busbra-controlled-v1/evaluation-raw-bfs-v1/report/summary.json"
                ],
            },
        ]
    }
    target = tmp_path / "questions.json"
    target.write_text(json.dumps(payload), encoding="utf-8")
    return target


def test_load_questions_preserves_fields(questions_file: Path):
    questions = load_questions(questions_file)
    assert [question.question_id for question in questions] == ["T1", "T2"]
    assert questions[1].seeds == ("run:E3-seed42",)


def test_load_questions_rejects_bad_entries(tmp_path: Path):
    target = tmp_path / "bad.json"
    target.write_text(json.dumps({"questions": [{"id": "", "question": "x"}]}), encoding="utf-8")
    with pytest.raises(ValueError):
        load_questions(target)
    empty = tmp_path / "empty.json"
    empty.write_text(json.dumps({"questions": []}), encoding="utf-8")
    with pytest.raises(ValueError):
        load_questions(empty)


def test_every_strategy_runs_on_the_fixture(synthetic_repo: Path, questions_file: Path):
    graph = build(synthetic_repo).graph
    questions = load_questions(questions_file)
    results = run(questions, graph)
    assert {result.strategy for result in results} == set(STRATEGIES)
    assert len(results) == len(questions) * len(STRATEGIES)
    assert all(result.elapsed_ms >= 0 for result in results)


def test_structural_strategy_finds_expected_nodes(synthetic_repo: Path, questions_file: Path):
    graph = build(synthetic_repo).graph
    results = run(load_questions(questions_file), graph)
    hop2 = [result for result in results if result.strategy == "hop2"]
    assert all(result.hit for result in hop2)


def test_summary_validates_cited_evidence(synthetic_repo: Path, questions_file: Path):
    graph = build(synthetic_repo).graph
    questions = load_questions(questions_file)
    summary = summarize(run(questions, graph), graph, synthetic_repo)
    assert summary["reference_validity"]["checked"] == 2
    assert summary["reference_validity"]["valid"] == 2
    assert set(summary["by_strategy"]) == set(STRATEGIES)
    for entry in summary["by_strategy"].values():
        assert 0.0 <= entry["hit_rate"] <= 1.0
