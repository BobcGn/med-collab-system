"""Copy the approved checkpoint unchanged into a new research-only bundle."""
from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

from app.inference.model_bundle import file_sha256, read_bundle_manifest
from app.inference.moe_bundle import CHECKPOINT_SHA256, moe_manifest


def prepare_bundle(checkpoint: Path, output: Path) -> Path:
    if checkpoint.is_symlink() or not checkpoint.is_file():
        raise ValueError("Checkpoint must be an existing regular file")
    if file_sha256(checkpoint) != CHECKPOINT_SHA256:
        raise ValueError("Only the approved original E3 seed42 best checkpoint is accepted")
    output = output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    target = output / "best.pt"
    with checkpoint.open("rb") as source, target.open("xb") as destination:
        shutil.copyfileobj(source, destination)
    if file_sha256(target) != CHECKPOINT_SHA256:
        raise ValueError("Copied checkpoint checksum mismatch")
    path = output / "manifest.json"
    with path.open("x", encoding="utf-8") as stream:
        json.dump(moe_manifest("best.pt"), stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write("\n")
    read_bundle_manifest(path)
    return path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkpoint", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    manifest = prepare_bundle(args.checkpoint, args.output)
    print(json.dumps({"manifest": str(manifest), "manifest_sha256": file_sha256(manifest),
                      "checkpoint_sha256": CHECKPOINT_SHA256, "model_loaded": False}))


if __name__ == "__main__":
    main()
