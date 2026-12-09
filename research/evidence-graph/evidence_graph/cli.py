"""Command line interface for building, inspecting and querying the evidence graph."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from evidence_graph.build import BuildReport, build, publish
from evidence_graph.graph import EvidenceGraph, load_snapshot
from evidence_graph.importers.claims import CLAIMS_DIR
from evidence_graph.schema import NodeType
from evidence_graph.search import (
    filter_nodes,
    find,
    impact,
    neighbors,
    parse_relations,
    path,
    policy_coverage,
    trace,
)

DEFAULT_REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_OUTPUT = Path(__file__).resolve().parents[1] / "snapshot"


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    try:
        return _dispatch(args)
    except (KeyError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="evidence-graph",
        description="Build and query the read-only medical imaging evidence graph.",
    )
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=DEFAULT_REPO_ROOT,
        help="repository root used to resolve provenance paths",
    )
    parser.add_argument(
        "--snapshot",
        type=Path,
        default=DEFAULT_OUTPUT / "graph-public.json",
        help="snapshot file used by read-only queries",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    build_cmd = sub.add_parser("build", help="rebuild the snapshot and source digests")
    build_cmd.add_argument("--output", type=Path, default=None)

    sub.add_parser("stats", help="print node and edge counts")

    find_cmd = sub.add_parser("find", help="keyword search over the graph")
    find_cmd.add_argument("query")
    find_cmd.add_argument("--limit", type=int, default=10)
    find_cmd.add_argument("--type", dest="node_type", choices=[t.value for t in NodeType])

    filter_cmd = sub.add_parser("filter", help="typed attribute filter")
    filter_cmd.add_argument("--type", dest="node_type", choices=[t.value for t in NodeType])
    filter_cmd.add_argument("--attr", action="append", default=[], metavar="KEY=VALUE")

    neighbors_cmd = sub.add_parser("neighbors", help="bounded BFS neighbourhood")
    neighbors_cmd.add_argument("node_id")
    neighbors_cmd.add_argument("--depth", type=int, default=1)
    neighbors_cmd.add_argument("--edges", action="append", default=[])
    neighbors_cmd.add_argument("--direction", choices=("out", "in", "both"), default="out")

    path_cmd = sub.add_parser("path", help="shortest provenance path between two nodes")
    path_cmd.add_argument("start_id")
    path_cmd.add_argument("goal_id")
    path_cmd.add_argument("--edges", action="append", default=[])
    path_cmd.add_argument("--direction", choices=("out", "in", "both"), default="both")

    trace_cmd = sub.add_parser("trace", help="forward provenance chain")
    trace_cmd.add_argument("node_id")

    impact_cmd = sub.add_parser("impact", help="reverse reachability from a bundle, run or hash")
    impact_cmd.add_argument("--bundle")
    impact_cmd.add_argument("--run")
    impact_cmd.add_argument("--manifest")
    impact_cmd.add_argument("--depth", type=int, default=3)

    coverage_cmd = sub.add_parser("policy-coverage", help="nodes a policy section constrains")
    coverage_cmd.add_argument("rule_id")

    export_cmd = sub.add_parser("export", help="export the loaded graph")
    export_cmd.add_argument("--format", choices=("json", "mermaid"), default="json")

    eval_cmd = sub.add_parser("eval", help="run the gold-question evaluation")
    eval_cmd.add_argument(
        "--questions",
        type=Path,
        default=Path(__file__).resolve().parents[1] / "eval" / "questions.json",
    )
    eval_cmd.add_argument("--write", type=Path, default=None, help="write results as Markdown")
    eval_cmd.add_argument(
        "--fail-under",
        type=float,
        default=None,
        help="exit non-zero when any strategy hit rate is below this value",
    )
    return parser


def _dispatch(args: argparse.Namespace) -> int:
    if args.command == "build":
        output = args.output or args.snapshot.parent
        report = build(args.repo_root)
        written = publish(report, output, args.repo_root)
        print(json.dumps(report.summary(), ensure_ascii=False, indent=2))
        print(f"snapshot: {written['snapshot']}")
        print(f"digests:  {written['digests']}")
        return 0

    graph = _load(args)

    if args.command == "stats":
        print(json.dumps(graph.stats(), ensure_ascii=False, indent=2))
        return 0
    if args.command == "find":
        results = find(
            graph,
            args.query,
            limit=args.limit,
            node_type=NodeType(args.node_type) if args.node_type else None,
        )
        _print_nodes(results)
        return 0 if results else 1
    if args.command == "filter":
        attributes = _parse_attributes(args.attr)
        results = filter_nodes(
            graph, NodeType(args.node_type) if args.node_type else None, attributes
        )
        _print_nodes(results)
        return 0 if results else 1
    if args.command == "neighbors":
        results = neighbors(
            graph, args.node_id, args.depth, parse_relations(args.edges), args.direction
        )
        for node, distance in results:
            print(f"{distance}\t{node.type.value}\t{node.id}\t{node.label}")
        return 0 if results else 1
    if args.command == "path":
        edges = path(graph, args.start_id, args.goal_id, parse_relations(args.edges))
        for edge in edges:
            print(f"{edge.source_id}\t{edge.relation.value}\t{edge.target_id}")
        return 0
    if args.command == "trace":
        steps = trace(graph, args.node_id)
        for step in steps:
            relation = step.edge.relation.value if step.edge else "ROOT"
            print(f"{step.depth}\t{relation}\t{step.node.type.value}\t{step.node.id}")
        return 0
    if args.command == "impact":
        entries = impact(
            graph,
            bundle_sha=args.bundle,
            run_id=args.run,
            manifest_sha=args.manifest,
            depth=args.depth,
        )
        for entry in entries:
            print(
                f"{entry.depth}\t{entry.direction}\t{entry.edge.relation.value}\t"
                f"{entry.node.type.value}\t{entry.node.id}"
            )
        return 0 if entries else 1
    if args.command == "policy-coverage":
        covered = policy_coverage(graph, args.rule_id)
        _print_nodes(covered)
        return 0 if covered else 1
    if args.command == "export":
        if args.format == "mermaid":
            print(_to_mermaid(graph))
        else:
            print(json.dumps(graph.to_dict(), ensure_ascii=False, indent=2, sort_keys=True))
        return 0
    if args.command == "eval":
        from evidence_graph.eval import load_questions, run, summarize

        questions = load_questions(args.questions)
        results = run(questions, graph)
        summary = summarize(results, graph, Path(args.repo_root))
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        if args.write:
            args.write.parent.mkdir(parents=True, exist_ok=True)
            args.write.write_text(_render_eval(summary, questions), encoding="utf-8")
            print(f"written: {args.write}")
        if args.fail_under is None:
            return 0
        rates = [entry["hit_rate"] for entry in summary["by_strategy"].values()]
        return 0 if all(rate >= args.fail_under for rate in rates) else 1
    raise ValueError(f"unknown command {args.command!r}")


def _load(args: argparse.Namespace) -> EvidenceGraph:
    if args.command == "build":
        return build(args.repo_root).graph
    return load_snapshot(args.snapshot)


def _print_nodes(nodes) -> None:
    for node in nodes:
        print(f"{node.type.value}\t{node.id}\t{node.label}")


def _parse_attributes(values: list[str]) -> dict[str, str]:
    attributes: dict[str, str] = {}
    for value in values:
        key, _, raw = value.partition("=")
        if not key or not _:
            raise ValueError(f"--attr expects KEY=VALUE, got {value!r}")
        attributes[key] = raw
    return attributes


def _render_eval(summary: dict, questions: list) -> str:
    lines = [
        "# 证据图谱审计检索评测",
        "",
        "由 `python -m evidence_graph.cli eval --write eval/results.md` 生成。",
        "策略与指标定义固定于 `evidence_graph/eval.py`，不按结果回调。",
        "",
        f"- 金标问题：{len(questions)} 条；top-k：{summary['top_k']}",
        f"- 引用有效率：{summary['reference_validity']['valid']}"
        f"/{summary['reference_validity']['checked']}",
        "",
        "| 策略 | 问题数 | 命中率 | 中位耗时 (ms) | 未命中 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for strategy, entry in summary["by_strategy"].items():
        misses = "、".join(entry["misses"]) or "—"
        lines.append(
            f"| {strategy} | {entry['questions']} | {entry['hit_rate']:.3f} | "
            f"{entry['median_latency_ms']:.3f} | {misses} |"
        )
    lines.extend(["", "## 图规模", "", "| 节点类型 | 数量 |", "| --- | --- |"])
    for node_type, count in summary["graph_stats"]["nodes_by_type"].items():
        lines.append(f"| {node_type} | {count} |")
    lines.extend(["", "| 关系 | 数量 |", "| --- | --- |"])
    for relation, count in summary["graph_stats"]["edges_by_relation"].items():
        lines.append(f"| {relation} | {count} |")
    lines.append("")
    return "\n".join(lines)


def _to_mermaid(graph: EvidenceGraph) -> str:
    lines = ["graph LR"]
    keep = {NodeType.RESEARCH_RESULT, NodeType.MODEL_BUNDLE, NodeType.TRAINING_RUN}
    for edge in graph.edges:
        if edge.source_id.startswith("evidence:") or edge.source_id.startswith("policy:"):
            continue
        source = graph.node(edge.source_id)
        target = graph.node(edge.target_id)
        if source.type not in keep and target.type not in keep:
            continue
        lines.append(
            f'  {_mermaid_id(edge.source_id)}["{_mermaid_label(source)}"]'
            f' -->|{edge.relation.value}|'
            f' {_mermaid_id(edge.target_id)}["{_mermaid_label(target)}"]'
        )
    return "\n".join(lines)


def _mermaid_id(node_id: str) -> str:
    return "n" + "".join(character if character.isalnum() else "_" for character in node_id)


def _mermaid_label(node) -> str:
    label = node.label.replace('"', "'")
    return label if len(label) <= 48 else label[:45] + "..."


__all__ = ["BuildReport", "CLAIMS_DIR", "main"]


if __name__ == "__main__":
    raise SystemExit(main())
