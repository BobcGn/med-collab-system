"""Freeze validation-only BFS choices for every model before one sealed evaluation."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import shutil
import time
from pathlib import Path

import numpy as np
import torch

from .data import load_manifest, manifest_sha256, read_original
from .evaluation import evaluate_one
from .metrics import morphology_features
from .models import build_model
from .reporting import summarize_evaluations

CANDIDATES = [1, 16, 64, 256]
EXPERIMENTS = ("E0", "E1", "E2", "E3")
SEEDS = (42, 43, 44)


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def publish(path: Path, value: dict | list) -> None:
    """Write a new immutable evidence file; never silently replace a selection."""
    serialized = json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    with path.open("x") as stream:
        stream.write(serialized)
    path.chmod(0o444)


def verify_training_sources(research_root: Path, snapshot: dict, expected: str) -> None:
    if snapshot["training_composite_sha256"] != expected:
        raise ValueError("Training snapshot does not match frozen suite")
    combined = hashlib.sha256()
    for relative, expected_hash in snapshot["files"].items():
        path = Path(relative)
        if path.is_absolute() or ".." in path.parts:
            raise ValueError("Unsafe snapshot path")
        source = research_root / path
        if source.is_symlink() or digest(source) != expected_hash:
            raise ValueError(f"Frozen training source/config changed: {relative}")
        combined.update(relative.encode())
        combined.update(source.read_bytes())
    if combined.hexdigest() != expected:
        raise ValueError("Reconstructed training source digest differs")


def evaluation_sources(research_root: Path) -> dict:
    paths = sorted((research_root / "moe_unet_research").rglob("*.py"))
    paths += sorted((research_root / "configs").glob("*.yaml"))
    paths += [
        research_root / name
        for name in ("experiment-protocol.md", "dataset-protocol.md", "SPEC.md")
    ]
    return {str(path.relative_to(research_root)): digest(path) for path in paths}


def training_strata(manifest: dict) -> dict:
    area, compactness = [], []
    for row in manifest["rows"]:
        if row["split"] != "train":
            continue
        _, target = read_original(manifest, row)
        shape = morphology_features(target)
        area.append(shape["area_px"] / target.size)
        if shape["compactness"] is not None:
            compactness.append(shape["compactness"])
    if not area or not compactness:
        raise ValueError("Cannot define strata without positive training masks")
    return {
        "area_fraction_q25": float(np.quantile(area, 0.25)),
        "area_fraction_q75": float(np.quantile(area, 0.75)),
        "compactness_q75": float(np.quantile(compactness, 0.75)),
        "source_split": "train",
        "sample_count": len(area),
        "definition": "image-level original-GT area/image-pixels and exposed-four-edge perimeter squared/(4*pi*area); geometric proxies, not clinical categories",
    }


def select_bfs(validation: dict) -> tuple[int, float]:
    chosen, best = None, -1.0
    for threshold in CANDIDATES:
        score = validation["variants"][f"bfs_{threshold}"]["macro_dice"]
        if score is None or not math.isfinite(score):
            raise ValueError("Invalid BFS validation score")
        if score > best:
            chosen, best = threshold, score
    return chosen, best


def authorize_test(
    selection_path: Path, expected_digest: str, inputs: dict, marker: Path
) -> dict:
    if digest(selection_path) != expected_digest:
        raise ValueError("Frozen validation selection changed")
    for path, expected in inputs.items():
        if digest(Path(path)) != expected:
            raise ValueError(f"Frozen evaluation input changed: {path}")
    proof = {
        "test_started": True,
        "selection_sha256": expected_digest,
        "selection_path": str(selection_path.resolve()),
        "started_unix": time.time(),
    }
    publish(marker, proof)
    return proof


def require_mps() -> None:
    if (
        not torch.backends.mps.is_available()
        or os.environ.get("PYTORCH_ENABLE_MPS_FALLBACK") == "1"
    ):
        raise RuntimeError("Evaluation requires MPS without silent CPU fallback")


def run_evaluation(suite: Path, manifest_path: Path, output: Path) -> dict:
    if output.exists():
        raise FileExistsError(f"Refusing existing evaluation directory: {output}")
    if (suite / "sealed-test-started.json").exists():
        raise FileExistsError(
            "Sealed test already started for this training suite; no automatic repeat"
        )
    require_mps()
    torch.set_num_threads(4)
    torch.use_deterministic_algorithms(True, warn_only=True)
    if (
        shutil.disk_usage(output.parent if output.parent.exists() else suite).free
        < 15_000_000_000
    ):
        raise RuntimeError("At least 15GB free required for complete test artifacts")
    research_root = Path(__file__).resolve().parents[1]
    state = json.loads((suite / "suite.json").read_text())
    frozen = json.loads((suite / "frozen-protocol.json").read_text())
    snapshot = json.loads((suite / "training-source-snapshot.json").read_text())
    verify_training_sources(research_root, snapshot, frozen["source_sha256"])
    manifest = load_manifest(manifest_path, verify_files=True)
    if manifest_sha256(manifest_path) != frozen["manifest_sha256"]:
        raise ValueError("Dataset manifest differs from training")
    expected_runs = {
        f"formal-{experiment}-seed{seed}"
        for experiment in EXPERIMENTS
        for seed in SEEDS
    }
    actual_runs = [
        entry["name"]
        for entry in state["completed"]
        if entry["name"].startswith("formal-")
    ]
    if (
        state["stage"] != "training_complete_awaiting_frozen_evaluation"
        or set(actual_runs) != expected_runs
        or len(actual_runs) != 12
    ):
        raise ValueError("The complete twelve-run suite is required")
    audit = json.loads((suite / "training-artifact-audit.json").read_text())
    hashes = {entry["run"]: entry["best_checkpoint_sha256"] for entry in audit}
    if set(hashes) != expected_runs or len(audit) != 12:
        raise ValueError("Missing/duplicate authenticated checkpoint audit")
    evaluation_code = evaluation_sources(research_root)
    inputs = {str(manifest_path.resolve()): digest(manifest_path)}
    for path in (
        suite / "frozen-protocol.json",
        suite / "training-source-snapshot.json",
        suite / "training-artifact-audit.json",
    ):
        inputs[str(path.resolve())] = digest(path)
    for relative, hash_ in evaluation_code.items():
        inputs[str((research_root / relative).resolve())] = hash_
    records = []
    for seed in SEEDS:
        for experiment in EXPERIMENTS:
            name = f"formal-{experiment}-seed{seed}"
            run = suite / name
            weight = run / "best.pt"
            if digest(weight) != hashes[name]:
                raise ValueError(f"Checkpoint changed: {name}")
            config = json.loads((run / "configuration.json").read_text())
            result = json.loads((run / "result.json").read_text())
            saved_val = json.loads((run / "best-validation.json").read_text())
            if (
                config["source_sha256"] != frozen["source_sha256"]
                or config["manifest_sha256"] != frozen["manifest_sha256"]
            ):
                raise ValueError("Run provenance differs")
            if (
                config["experiment"] != experiment
                or config["seed"] != seed
                or result["status"] != "completed"
                or result["test_used"]
            ):
                raise ValueError("Unexpected run metadata")
            if config["probability_threshold"] != 0.5:
                raise ValueError("Frozen threshold must be 0.5")
            for path in (
                weight,
                run / "configuration.json",
                run / "result.json",
                run / "best-validation.json",
            ):
                inputs[str(path.resolve())] = digest(path)
            records.append(
                {
                    "name": name,
                    "experiment": experiment,
                    "seed": seed,
                    "config": config,
                    "training": result,
                    "saved_val": saved_val,
                    "weight": weight,
                }
            )
    output.mkdir(parents=True)
    start = time.perf_counter()
    publish(
        output / "input-authentication.json",
        {
            "inputs": inputs,
            "evaluation_code": evaluation_code,
            "training_source_sha256": frozen["source_sha256"],
            "manifest_sha256": frozen["manifest_sha256"],
        },
    )
    strata = training_strata(manifest)
    publish(output / "training-only-strata.json", strata)
    progress = {
        "stage": "validation_selection",
        "validation_completed": [],
        "test_completed": [],
        "test_started": False,
    }

    def progress_write():
        temporary = output / "progress.json.tmp"
        temporary.write_text(json.dumps(progress, indent=2, allow_nan=False) + "\n")
        temporary.replace(output / "progress.json")

    def load_model(record):
        model = build_model(
            record["experiment"],
            record["config"]["base_channels"],
            record["config"]["expert_width"],
            record["config"]["router_hidden"],
        )
        checkpoint = torch.load(record["weight"], map_location="cpu", weights_only=True)
        if (
            checkpoint["source_sha256"] != frozen["source_sha256"]
            or checkpoint["manifest_sha256"] != frozen["manifest_sha256"]
            or checkpoint["epoch"] != record["training"]["best_epoch"]
        ):
            raise ValueError("Checkpoint embedded provenance differs")
        model.load_state_dict(checkpoint["model_state_dict"], strict=True)
        return model.to("mps").eval()

    try:
        progress_write()
        selections = []
        for record in records:
            model = load_model(record)
            validation = evaluate_one(
                manifest,
                model,
                record["config"],
                "val",
                output / "validation" / record["name"],
                CANDIDATES,
            )
            raw = validation["variants"]["raw"]["macro_dice"]
            if abs(raw - record["saved_val"]["macro_dice"]) > 1e-6:
                raise ValueError(f"Recomputed validation differs for {record['name']}")
            threshold, best = select_bfs(validation)
            record["bfs_min_size"] = threshold
            selections.append(
                {
                    "run": record["name"],
                    "experiment": record["experiment"],
                    "seed": record["seed"],
                    "weight_sha256": hashes[record["name"]],
                    "best_epoch": record["training"]["best_epoch"],
                    "raw_validation_dice": raw,
                    "bfs_min_size": threshold,
                    "bfs_validation_dice": best,
                    "all_candidate_validation_dice": {
                        str(t): validation["variants"][f"bfs_{t}"]["macro_dice"]
                        for t in CANDIDATES
                    },
                }
            )
            progress["validation_completed"].append(record["name"])
            progress_write()
            print(
                json.dumps({"event": "validation_selected", **selections[-1]}),
                flush=True,
            )
            del model
            torch.mps.empty_cache()
        selection_path = output / "frozen-validation-selection.json"
        publish(
            selection_path,
            {
                "intended_use": "research_non_diagnostic",
                "candidates": CANDIDATES,
                "probability_threshold": 0.5,
                "criterion": "strict max val macro Dice, smaller area on ties",
                "manifest_sha256": frozen["manifest_sha256"],
                "inputs": inputs,
                "strata": strata,
                "selections": selections,
                "test_scored": False,
            },
        )
        selection_digest = digest(selection_path)
        publish(
            output / "frozen-validation-selection.sha256.json",
            {"sha256": selection_digest},
        )
        load_manifest(manifest_path, verify_files=True)
        authorization = authorize_test(
            selection_path, selection_digest, inputs, suite / "sealed-test-started.json"
        )
        publish(output / "test-started.json", authorization)
        progress.update(
            stage="sealed_test", test_started=True, selection_sha256=selection_digest
        )
        progress_write()
        evaluated = []
        for record in records:
            if digest(selection_path) != selection_digest:
                raise ValueError("Frozen selection changed during testing")
            for path, expected in inputs.items():
                if digest(Path(path)) != expected:
                    raise ValueError(f"Input changed during testing: {path}")
            model = load_model(record)
            test = evaluate_one(
                manifest,
                model,
                record["config"],
                "test",
                output / "test" / record["name"],
                [record["bfs_min_size"]],
                strata=strata,
                authorization=authorization,
            )
            evaluated.append(
                {
                    "experiment": record["experiment"],
                    "seed": record["seed"],
                    "best_epoch": record["training"]["best_epoch"],
                    "trained_epochs": record["training"]["epochs"],
                    "bfs_min_size": record["bfs_min_size"],
                    "test": test,
                    "training": record["training"],
                }
            )
            progress["test_completed"].append(record["name"])
            progress_write()
            print(
                json.dumps(
                    {
                        "event": "sealed_test_completed",
                        "run": record["name"],
                        "variants": test["variants"],
                    }
                ),
                flush=True,
            )
            del model
            torch.mps.empty_cache()
        load_manifest(manifest_path, verify_files=True)
        summary = summarize_evaluations(evaluated, output / "report")
        publish(
            output / "evaluation-complete.json",
            {
                "status": "completed",
                "test_model_count": 12,
                "selection_sha256": selection_digest,
                "evaluation_wall_seconds": time.perf_counter() - start,
                "summary": summary,
            },
        )
        publish(
            suite / "sealed-evaluation-complete.json",
            {
                "status": "completed",
                "output": str(output.resolve()),
                "selection_sha256": selection_digest,
                "completion_record_sha256": digest(output / "evaluation-complete.json"),
            },
        )
        progress.update(
            stage="completed", evaluation_wall_seconds=time.perf_counter() - start
        )
        progress_write()
        return summary
    except BaseException as error:
        progress.update(
            stage="stopped_on_failure",
            error={"type": type(error).__name__, "message": str(error)},
        )
        progress_write()
        raise


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    run_evaluation(args.suite, args.manifest, args.output)


if __name__ == "__main__":
    main()
