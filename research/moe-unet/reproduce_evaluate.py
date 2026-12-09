"""Evaluate reproduction runs written by ``moe_unet_research.train``.

This is a reproduction aid, not the frozen suite driver: it scores only the runs
that were retrained in this session, on the new manifest, and writes its evidence
next to those runs. It never touches the frozen BUS-BRA evidence tree.

Usage:
    python reproduce_evaluate.py --manifest <manifest.json> \
        --run .data/moe-unet/repro-.../formal-E3-seed42 \
        --threshold 256 --split val
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import torch

from moe_unet_research.data import load_manifest
from moe_unet_research.evaluation import evaluate_one
from moe_unet_research.models import build_model


def load_run(run_dir: Path) -> tuple[dict, torch.nn.Module, dict]:
    configuration = json.loads((run_dir / "configuration.json").read_text(encoding="utf-8"))
    checkpoint = torch.load(run_dir / "best.pt", map_location="cpu", weights_only=True)
    experiment = checkpoint["experiment"]
    model = build_model(
        experiment,
        base_channels=configuration["base_channels"],
        expert_width=configuration["expert_width"],
        router_hidden=configuration["router_hidden"],
    )
    model.load_state_dict(checkpoint["model_state_dict"], strict=True)
    if not torch.backends.mps.is_available():
        raise RuntimeError("Reproduction evaluation requires MPS, matching the frozen runs")
    model.to(torch.device("mps")).eval()
    return configuration, model, checkpoint


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--threshold", type=int, required=True)
    parser.add_argument("--split", choices=("val", "test"), default="val")
    args = parser.parse_args()

    manifest = load_manifest(args.manifest, verify_files=True)
    configuration, model, checkpoint = load_run(args.run)
    authorization = None
    if args.split == "test":
        authorization = json.loads(
            (args.run / "reproduction-test-started.json").read_text(encoding="utf-8")
        )
    summary = evaluate_one(
        manifest,
        model,
        configuration,
        args.split,
        args.output,
        [args.threshold],
        authorization=authorization,
    )
    record = {
        "run": str(args.run),
        "split": args.split,
        "experiment": checkpoint["experiment"],
        "seed": checkpoint["seed"],
        "checkpoint_epoch": checkpoint["epoch"],
        "manifest_sha256": checkpoint["manifest_sha256"],
        "source_sha256": checkpoint["source_sha256"],
        "bfs_min_pixels": args.threshold,
        "summary": summary,
    }
    (args.output / "reproduction.json").write_text(
        json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps({"event": "evaluated", "run": record["run"], "split": args.split}))


if __name__ == "__main__":
    main()
