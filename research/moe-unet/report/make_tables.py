#!/usr/bin/env python3
"""Generate the report's Markdown tables from frozen evidence.

Read-only: this script never trains, scores or rewrites artifacts. It only
reads ``summary.json`` and the mechanism CSV tables and emits Markdown.
Run from the repository root or anywhere; paths resolve from this file.
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
SUITE = REPO_ROOT / ".data/moe-unet/runs/busbra-controlled-v1"
SUMMARY = SUITE / "evaluation-raw-bfs-v1" / "report" / "summary.json"
MECH_TABLES = SUITE / "mechanism-intervention-v1" / "report" / "tables"
DEFAULT_OUT = Path(__file__).resolve().parent / "build" / "tables.md"

EXPERIMENTS = ("E0", "E1", "E2", "E3")
MECH_ORDER_E3 = (
    "I0", "I1", "I4",
    "I2-A", "I2-B", "I2-C",
    "I3-A", "I3-B", "I3-C",
    "I3-RMS-A", "I3-RMS-B", "I3-RMS-C",
)


def num(value: float, digits: int = 6) -> str:
    return f"{value:.{digits}f}"


def mean_sd(entry: dict, digits: int = 6) -> str:
    return f"{num(entry['mean'], digits)} ± {num(entry['sample_std'], digits)}"


def load_summary(path: Path) -> dict:
    with path.open(encoding="utf-8") as stream:
        return json.load(stream)


def table_test_macro(summary: dict) -> str:
    lines = [
        "| 模型 | 变体 | Dice | IoU | Precision | Recall | HD95 (px, finite-only) |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for experiment in EXPERIMENTS:
        for variant in ("raw", "bfs"):
            metrics = summary["experiments"][experiment]["variants"][variant]["metrics"]
            lines.append(
                f"| {experiment} | {variant} | {mean_sd(metrics['dice'])} | "
                f"{mean_sd(metrics['iou'])} | {mean_sd(metrics['precision'])} | "
                f"{mean_sd(metrics['recall'])} | {mean_sd(metrics['hd95_px'])} |"
            )
    return "\n".join(lines)


def table_paired(summary: dict) -> str:
    lines = [
        "| 对比 | seed 42 | seed 43 | seed 44 | 均值 ± 样本 SD |",
        "| --- | --- | --- | --- | --- |",
    ]
    for contrast in ("E1-E0", "E2-E1", "E3-E2", "E3-E0"):
        entry = summary["paired_raw_dice_differences"][contrast]
        by_seed = {row["seed"]: row["difference"] for row in entry["per_seed"]}
        cells = " | ".join(num(by_seed[seed]) for seed in (42, 43, 44))
        lines.append(f"| {contrast} | {cells} | {mean_sd(entry)} |")
    return "\n".join(lines)


def table_routing(summary: dict) -> str:
    lines = [
        "| seed | 平均权重 g1/g2/g3 | 平均熵 | 归一化熵 | argmax 使用率 g1/g2/g3 | collapse_warning |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for row in summary["routing"]["per_seed"]:
        weights = " / ".join(num(value, 4) for value in row["mean_weights"])
        argmax = " / ".join(num(value, 4) for value in row["argmax_usage"])
        lines.append(
            f"| {row['seed']} | {weights} | {num(row['mean_entropy'], 4)} | "
            f"{num(row['normalized_entropy'], 4)} | {argmax} | {row['collapse_warning']} |"
        )
    return "\n".join(lines)


def table_resources(summary: dict) -> str:
    lines = [
        "| 模型 | 参数 | 名义 MACs/图 | batch1 推理 ms | 训练 wall s（均值） |",
        "| --- | --- | --- | --- | --- |",
    ]
    for experiment in EXPERIMENTS:
        resources = summary["experiments"][experiment]["resources"]
        lines.append(
            f"| {experiment} | {int(resources['parameters']['mean']):,} | "
            f"{int(resources['conv_linear_macs_per_image']['mean']):,} | "
            f"{num(resources['inference_ms_batch1']['mean'], 2)} | "
            f"{num(resources['training_wall_seconds']['mean'], 2)} |"
        )
    return "\n".join(lines)


def table_strata(summary: dict) -> str:
    groups = (
        ("size", "large"),
        ("size", "middle"),
        ("size", "small"),
        ("boundary", "complex"),
        ("boundary", "ordinary"),
    )
    lines = [
        "| 几何层 | 组 | " + " | ".join(EXPERIMENTS) + " |",
        "| --- | --- | " + " | ".join("---" for _ in EXPERIMENTS) + " |",
    ]
    for dimension, group in groups:
        cells = []
        for experiment in EXPERIMENTS:
            stratified = summary["experiments"][experiment]["stratified"]["raw"]
            entry = stratified[dimension][group]["metrics"]["dice"]
            cells.append(mean_sd(entry))
        lines.append(f"| {dimension} | {group} | " + " | ".join(cells) + " |")
    return "\n".join(lines)


def table_mechanism(experiment: str) -> str:
    path = MECH_TABLES / "segmentation-fixed-three-seed.csv"
    rows = [row for row in csv.DictReader(path.open(encoding="utf-8"))
            if row["experiment"] == experiment and row["variant"] == "raw"]
    by_id = {row["intervention"]: row for row in rows}
    order = [item for item in MECH_ORDER_E3 if item in by_id]
    lines = [
        "| 条件 | Case Dice 均值 ± seed SD | 相对 I0 | 95% Case 区间 |",
        "| --- | --- | --- | --- |",
    ]
    for intervention in order:
        row = by_id[intervention]
        ci = f"[{num(float(row['case_delta_dice_low']))}, {num(float(row['case_delta_dice_high']))}]"
        lines.append(
            f"| {intervention} | {num(float(row['case_dice']))} ± {num(float(row['seed_sd_case_dice']))} | "
            f"{num(float(row['case_delta_dice']))} | {ci} |"
        )
    return "\n".join(lines)


def assert_evidence(summary: dict) -> None:
    def close(actual: float, expected: float, label: str) -> None:
        if abs(actual - expected) > 1e-6:
            raise AssertionError(f"{label}: {actual} != {expected}")

    close(summary["experiments"]["E3"]["variants"]["raw"]["metrics"]["dice"]["mean"],
          0.875729, "E3 raw dice")
    close(summary["paired_raw_dice_differences"]["E3-E2"]["mean"],
          0.005769601343996178, "E3-E2 mean")
    close(summary["paired_raw_dice_differences"]["E3-E0"]["mean"],
          0.0159812, "E3-E0 mean")
    usage = summary["routing"]["per_seed"][0]["argmax_usage"]
    if usage != [0.0, 0.0, 1.0]:
        raise AssertionError(f"routing argmax changed: {usage}")

    path = MECH_TABLES / "segmentation-fixed-three-seed.csv"
    rows = {(row["experiment"], row["intervention"], row["variant"]): row
            for row in csv.DictReader(path.open(encoding="utf-8"))}
    close(float(rows[("E3", "I0", "raw")]["case_dice"]), 0.8736905400933622, "E3 I0")
    close(float(rows[("E3", "I4", "raw")]["case_delta_dice"]), -0.008025290495255098, "E3 I4 delta")
    close(float(rows[("E3", "I2-C", "raw")]["case_delta_dice"]), -0.09706659891424449, "E3 I2-C")


def build(summary: dict) -> str:
    return "\n\n".join(
        (
            "## Test macro metrics（287 图/seed，均值 ± 样本 SD，n=3）\n\n" + table_test_macro(summary),
            "## 配对 raw Dice 差（逐 seed 与均值）\n\n" + table_paired(summary),
            "## E3 路由（验证选择集，逐 seed）\n\n" + table_routing(summary),
            "## 参数、计算与资源\n\n" + table_resources(summary),
            "## 几何分层 raw Dice\n\n" + table_strata(summary),
            "## E3 机制干预（Validation，Case 等权 raw Dice）\n\n" + table_mechanism("E3"),
            "## E2 机制干预（固定融合辅助对照）\n\n" + table_mechanism("E2"),
        )
    ) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--summary", type=Path, default=SUMMARY)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--check", action="store_true", help="run assertions only")
    args = parser.parse_args()

    summary = load_summary(args.summary)
    assert_evidence(summary)
    if args.check:
        print("evidence assertions: PASS")
        return 0

    output = build(summary)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(output, encoding="utf-8")
    print(output)
    print(f"\nwrote {args.out}", file=__import__("sys").stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
