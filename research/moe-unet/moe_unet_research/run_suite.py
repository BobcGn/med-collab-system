"""Sequential MPS suite: all four pilots must pass before twelve formal runs."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from .data import load_manifest, manifest_sha256
from .resources import source_fingerprint
from .train import save_json

CONFIGS = {
    "E0": "baseline.yaml",
    "E1": "capacity_control.yaml",
    "E2": "fixed_moe.yaml",
    "E3": "soft_routing_moe.yaml",
}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--pilot-only", action="store_true")
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(f"Refusing existing suite output {args.output}")
    load_manifest(args.manifest, verify_files=True)
    fingerprint = source_fingerprint()
    manifest_hash = manifest_sha256(args.manifest)
    config_root = Path(__file__).resolve().parents[1] / "configs"
    args.output.mkdir(parents=True)
    frozen = {
        "source_sha256": fingerprint,
        "manifest_sha256": manifest_hash,
        "seeds": [42, 43, 44],
        "experiments": list(CONFIGS),
        "model_selection": "original-size val raw macro Dice strict improvement; first epoch on ties",
        "threshold": 0.5,
        "test_used": False,
        "intended_use": "research_non_diagnostic",
        "pilot_required": True,
        "started_unix": time.time(),
    }
    save_json(args.output / "frozen-protocol.json", frozen)
    state = {"stage": "pilot", "completed": [], "active": None}
    save_json(args.output / "suite.json", state)
    try:
        for phase, seeds in (("pilot", [42]), ("formal", [42, 43, 44])):
            if phase == "formal" and args.pilot_only:
                break
            state["stage"] = phase
            for seed in seeds:
                for experiment, config in CONFIGS.items():
                    if (
                        source_fingerprint() != fingerprint
                        or manifest_sha256(args.manifest) != manifest_hash
                    ):
                        raise RuntimeError(
                            "Frozen training source/config/manifest changed; refusing mixed-protocol suite"
                        )
                    name = f"{phase}-{experiment}-seed{seed}"
                    directory = args.output / name
                    state["active"] = name
                    save_json(args.output / "suite.json", state)
                    command = [
                        sys.executable,
                        "-m",
                        "moe_unet_research.train",
                        "--manifest",
                        str(args.manifest.resolve()),
                        "--config",
                        str(config_root / config),
                        "--output",
                        str(directory.resolve()),
                        "--seed",
                        str(seed),
                    ]
                    if phase == "pilot":
                        command.append("--pilot")
                    print(
                        json.dumps(
                            {"event": "suite_run", "name": name, "command": command}
                        ),
                        flush=True,
                    )
                    with (args.output / f"{name}.log").open("x") as log:
                        process = subprocess.Popen(
                            command,
                            stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT,
                            text=True,
                            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
                        )
                        try:
                            for line in process.stdout:
                                log.write(line)
                                log.flush()
                                print(line, end="", flush=True)
                            code = process.wait()
                        except BaseException:
                            process.terminate()
                            try:
                                process.wait(timeout=15)
                            except subprocess.TimeoutExpired:
                                process.kill()
                                process.wait()
                            raise
                    if code != 0:
                        raise RuntimeError(
                            f"{name} failed with exit {code}; queue stopped, see log"
                        )
                    result = json.loads((directory / "result.json").read_text())
                    if result["status"] != "completed" or result["test_used"]:
                        raise RuntimeError(
                            "Unexpected run status or forbidden test access"
                        )
                    state["completed"].append({"name": name, "result": result})
                    state["active"] = None
                    save_json(args.output / "suite.json", state)
        state["stage"] = (
            "pilot_complete"
            if args.pilot_only
            else "training_complete_awaiting_frozen_evaluation"
        )
        state["finished_unix"] = time.time()
        save_json(args.output / "suite.json", state)
        print(
            json.dumps(
                {
                    "event": "suite_completed",
                    "stage": state["stage"],
                    "runs": len(state["completed"]),
                }
            ),
            flush=True,
        )
    except BaseException as error:
        state["stage"] = "stopped_on_failure"
        state["error"] = {"type": type(error).__name__, "message": str(error)}
        save_json(args.output / "suite.json", state)
        raise


if __name__ == "__main__":
    main()
