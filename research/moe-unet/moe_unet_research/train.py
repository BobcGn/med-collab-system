"""Train/validation only. There is intentionally no test-split option here."""

from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.metadata
import json
import math
import os
import platform
import random
import time
from pathlib import Path

import numpy as np
import torch
import yaml
from torch.utils.data import DataLoader

from .data import (
    SegmentationDataset,
    load_manifest,
    manifest_sha256,
    restore_probability,
)
from .losses import BCEDiceLoss
from .metrics import aggregate_metrics, binary_metrics, routing_summary
from .models import build_model
from .resources import memory_snapshot, model_resources, source_fingerprint, synchronize


def save_json(path: Path, value: dict | list) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    )
    temporary.replace(path)


def write_rows(path: Path, rows: list[dict]) -> None:
    if not rows:
        raise ValueError("Cannot write empty evaluation results")
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def seed_all(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    torch.use_deterministic_algorithms(True, warn_only=True)


def pilot_ids(manifest: dict, split: str, per_class_cases: int) -> list[str]:
    selected = set()
    rows = [row for row in manifest["rows"] if row["split"] == split]
    for label in sorted({row["pathology"] for row in rows}):
        cases = sorted({row["case"] for row in rows if row["pathology"] == label})
        selected.update(cases[:per_class_cases])
    return [row["id"] for row in rows if row["case"] in selected]


def validate(
    model, dataset, loader, device, threshold: float
) -> tuple[dict, list[dict]]:
    if dataset.split != "val":
        raise ValueError("Training validation may only consume the val split")
    model.eval()
    rows = []
    with torch.inference_mode():
        for batch in loader:
            detail = model.forward_details(batch["image"].to(device))
            probabilities = detail["logits"].sigmoid().cpu().numpy()[:, 0]
            if not np.isfinite(probabilities).all():
                raise FloatingPointError("Non-finite validation probability")
            weights = detail["router_weights"]
            if weights is not None:
                weights = weights.cpu().numpy()
            features = detail["expert_features"]
            similarities = None
            rms = None
            if features is not None:
                flat = features.flatten(2)
                normalized = torch.nn.functional.normalize(flat, dim=2)
                similarities = (
                    torch.bmm(normalized, normalized.transpose(1, 2)).cpu().numpy()
                )
                rms = flat.square().mean(dim=2).sqrt().cpu().numpy()
            for index, id_ in enumerate(batch["id"]):
                _, target = dataset.original_pair(id_)
                probability = restore_probability(probabilities[index], *target.shape)
                row = {
                    "id": id_,
                    **binary_metrics(
                        (probability >= threshold).astype(np.uint8), target
                    ),
                }
                for expert in range(3):
                    row[f"weight_{expert}"] = (
                        float(weights[index, expert]) if weights is not None else None
                    )
                    row[f"expert_{expert}_feature_rms"] = (
                        float(rms[index, expert]) if rms is not None else None
                    )
                row["routing_entropy"] = (
                    float(
                        -(
                            weights[index] * np.log(np.maximum(weights[index], 1e-12))
                        ).sum()
                    )
                    if weights is not None
                    else None
                )
                for a, b in ((0, 1), (0, 2), (1, 2)):
                    row[f"expert_cosine_{a}_{b}"] = (
                        float(similarities[index, a, b])
                        if similarities is not None
                        else None
                    )
                rows.append(row)
    summary = aggregate_metrics(rows)
    routed = [row for row in rows if row["weight_0"] is not None]
    if routed:
        w = np.array([[row[f"weight_{i}"] for i in range(3)] for row in routed])
        summary["routing"] = {
            **routing_summary(w),
            "argmax_tie_note": "Equal maxima select first index; fixed averaging is not router collapse.",
        }
    return summary, rows


def run_training(
    manifest_path: Path, config_path: Path, output: Path, seed: int, pilot: bool = False
) -> dict:
    if output.exists():
        raise FileExistsError(f"Refusing existing run directory: {output}")
    config = yaml.safe_load(config_path.read_text())
    required = {
        "experiment",
        "base_channels",
        "expert_width",
        "router_hidden",
        "input_size",
        "batch_size",
        "learning_rate",
        "max_epochs",
        "patience",
        "probability_threshold",
        "augment",
        "num_threads",
        "device",
    }
    if not required.issubset(config):
        raise ValueError(f"Missing configuration fields: {required - set(config)}")
    if config["device"] != "mps" or not torch.backends.mps.is_available():
        raise RuntimeError(
            "This frozen run requires available MPS; no silent CPU fallback"
        )
    if os.environ.get("PYTORCH_ENABLE_MPS_FALLBACK") == "1":
        raise RuntimeError(
            "Silent MPS CPU fallback is not permitted in this comparison"
        )
    torch.set_num_threads(config["num_threads"])
    seed_all(seed)
    device = torch.device("mps")
    manifest = load_manifest(manifest_path, verify_files=True)
    train_ids = pilot_ids(manifest, "train", 4) if pilot else None
    val_ids = pilot_ids(manifest, "val", 2) if pilot else None
    train_data = SegmentationDataset(
        manifest,
        "train",
        size=config["input_size"],
        seed=seed,
        augment=config["augment"],
        ids=train_ids,
    )
    val_data = SegmentationDataset(
        manifest,
        "val",
        size=config["input_size"],
        seed=seed,
        augment=False,
        ids=val_ids,
    )
    generator = torch.Generator().manual_seed(seed)
    train_loader = DataLoader(
        train_data,
        batch_size=config["batch_size"],
        shuffle=True,
        generator=generator,
        num_workers=0,
    )
    val_loader = DataLoader(
        val_data, batch_size=config["batch_size"], shuffle=False, num_workers=0
    )
    model = build_model(
        config["experiment"],
        config["base_channels"],
        config["expert_width"],
        config["router_hidden"],
    ).to(device)
    criterion = BCEDiceLoss()
    optimizer = torch.optim.Adam(model.parameters(), lr=config["learning_rate"])
    output.mkdir(parents=True)
    effective = {
        **config,
        "seed": seed,
        "pilot": pilot,
        "max_epochs": 1 if pilot else config["max_epochs"],
        "patience": 1 if pilot else config["patience"],
        "train_ids": train_ids,
        "val_ids": val_ids,
        "train_image_count": len(train_data),
        "val_image_count": len(val_data),
        "manifest_sha256": manifest_sha256(manifest_path),
        "source_sha256": source_fingerprint(),
        "config_sha256": hashlib.sha256(config_path.read_bytes()).hexdigest(),
        "intended_use": "research_non_diagnostic",
        "test_used": False,
    }
    save_json(output / "configuration.json", effective)
    save_json(
        output / "environment.json",
        {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "torch": torch.__version__,
            "dependencies": {
                key: importlib.metadata.version(key)
                for key in ("numpy", "pillow", "pyyaml", "scipy")
            },
            "device": str(device),
            "determinism": "seeded; deterministic algorithms warn_only; cross-device/bitwise reproducibility not guaranteed",
        },
    )
    resources = model_resources(model, config["input_size"], device)
    save_json(output / "resources.json", resources)
    print(
        json.dumps(
            {
                "event": "run_started",
                "experiment": config["experiment"],
                "seed": seed,
                "pilot": pilot,
                "resources": resources,
            }
        ),
        flush=True,
    )
    best = -1.0
    stale = 0
    history = []
    observed_memory = {}
    start = time.perf_counter()
    try:
        for epoch in range(1, effective["max_epochs"] + 1):
            epoch_start = time.perf_counter()
            train_data.set_epoch(epoch)
            model.train()
            loss_sum = 0.0
            for batch_index, batch in enumerate(train_loader):
                optimizer.zero_grad(set_to_none=True)
                logits = model(batch["image"].to(device))
                loss = criterion(logits, batch["mask"].to(device))
                if not torch.isfinite(loss).item():
                    raise FloatingPointError("Non-finite loss")
                loss.backward()
                if batch_index == 0:
                    if any(
                        p.grad is not None and not torch.isfinite(p.grad).all().item()
                        for p in model.parameters()
                    ):
                        raise FloatingPointError("Non-finite gradient")
                optimizer.step()
                loss_sum += loss.item() * len(batch["id"])
                for key, value in memory_snapshot(device).items():
                    observed_memory[key] = max(observed_memory.get(key, 0), value)
            synchronize(device)
            train_seconds = time.perf_counter() - epoch_start
            val_start = time.perf_counter()
            summary, per_image = validate(
                model, val_data, val_loader, device, config["probability_threshold"]
            )
            score = summary["macro_dice"]
            if score is None or not math.isfinite(score):
                raise FloatingPointError("Non-finite/empty validation score")
            record = {
                "epoch": epoch,
                "train_loss": loss_sum / len(train_data),
                "val_raw_macro_dice": score,
                "train_seconds": train_seconds,
                "val_seconds": time.perf_counter() - val_start,
                "val": summary,
            }
            history.append(record)
            checkpoint = {
                "schema_version": 1,
                "model_state_dict": model.state_dict(),
                "epoch": epoch,
                "experiment": config["experiment"],
                "seed": seed,
                "manifest_sha256": effective["manifest_sha256"],
                "source_sha256": effective["source_sha256"],
            }
            if score > best:
                best, stale = score, 0
                torch.save(checkpoint, output / "best.pt")
                write_rows(output / "best-validation.csv", per_image)
                save_json(output / "best-validation.json", summary)
            else:
                stale += 1
            torch.save(
                {**checkpoint, "optimizer_state_dict": optimizer.state_dict()},
                output / "last.pt",
            )
            save_json(output / "history.json", history)
            print(
                json.dumps(
                    {
                        "event": "epoch",
                        "experiment": config["experiment"],
                        "seed": seed,
                        **record,
                    }
                ),
                flush=True,
            )
            if stale >= effective["patience"]:
                break
        result = {
            "status": "completed",
            "experiment": config["experiment"],
            "seed": seed,
            "pilot": pilot,
            "epochs": len(history),
            "best_epoch": max(history, key=lambda x: x["val_raw_macro_dice"])["epoch"],
            "best_val_raw_macro_dice": best,
            "training_wall_seconds": time.perf_counter() - start,
            "observed_memory_maxima": observed_memory,
            "memory_note": "MPS maximum of batch-end snapshots, not exact allocator/full-system peak; RSS is process-lifetime macOS ru_maxrss",
            "test_used": False,
            "resources": resources,
        }
        save_json(output / "result.json", result)
        print(json.dumps({"event": "run_completed", **result}), flush=True)
        return result
    except BaseException as error:
        save_json(
            output / "failure.json",
            {
                "error_type": type(error).__name__,
                "message": str(error),
                "completed_epochs": len(history),
                "test_used": False,
            },
        )
        raise


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--pilot", action="store_true")
    args = parser.parse_args()
    run_training(args.manifest, args.config, args.output, args.seed, args.pilot)


if __name__ == "__main__":
    main()
