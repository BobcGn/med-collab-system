"""Freeze/gate tests use fake models and summaries, never real dataset scoring."""

import hashlib
import json
from types import SimpleNamespace

import pytest
from moe_unet_research import evaluate_suite as es


def test_selection_uses_validation_and_smaller_tie():
    value = {
        "variants": {
            f"bfs_{t}": {"macro_dice": s}
            for t, s in zip(es.CANDIDATES, [0.4, 0.6, 0.6, 0.5])
        }
    }
    assert es.select_bfs(value) == (16, 0.6)
    value["variants"]["bfs_64"]["macro_dice"] = float("nan")
    with pytest.raises(ValueError):
        es.select_bfs(value)


def test_mps_guard_rejects_missing_device_and_cpu_fallback(monkeypatch):
    monkeypatch.setattr(es.torch.backends.mps, "is_available", lambda: False)
    with pytest.raises(RuntimeError, match="requires MPS"):
        es.require_mps()
    monkeypatch.setattr(es.torch.backends.mps, "is_available", lambda: True)
    monkeypatch.setenv("PYTORCH_ENABLE_MPS_FALLBACK", "1")
    with pytest.raises(RuntimeError, match="CPU fallback"):
        es.require_mps()
    monkeypatch.delenv("PYTORCH_ENABLE_MPS_FALLBACK")
    es.require_mps()


def test_original_training_snapshot_detects_changes(tmp_path):
    path = tmp_path / "x.py"
    path.write_text("x=1")
    h = hashlib.sha256(b"x.pyx=1").hexdigest()
    snapshot = {"training_composite_sha256": h, "files": {"x.py": es.digest(path)}}
    es.verify_training_sources(tmp_path, snapshot, h)
    path.write_text("x=2")
    with pytest.raises(ValueError, match="changed"):
        es.verify_training_sources(tmp_path, snapshot, h)


def test_test_marker_and_selection_must_be_immutable(tmp_path):
    selection, input_ = tmp_path / "selection.json", tmp_path / "input"
    es.publish(selection, {"test_scored": False})
    input_.write_text("frozen")
    marker = tmp_path / "started.json"
    proof = es.authorize_test(
        selection, es.digest(selection), {str(input_): es.digest(input_)}, marker
    )
    assert proof["test_started"]
    with pytest.raises(FileExistsError):
        es.authorize_test(
            selection, es.digest(selection), {str(input_): es.digest(input_)}, marker
        )
    input_.write_text("changed")
    with pytest.raises(ValueError, match="changed"):
        es.authorize_test(
            selection,
            es.digest(selection),
            {str(input_): hashlib.sha256(b"frozen").hexdigest()},
            tmp_path / "other.json",
        )


def fake_suite(
    monkeypatch, tmp_path, *, fail_validation=None, mutate_before_test=False
):
    suite = tmp_path / "trained"
    suite.mkdir()
    manifest = tmp_path / "manifest.json"
    manifest.write_text("{}")
    formal, audit = [], []
    for seed in es.SEEDS:
        for experiment in es.EXPERIMENTS:
            name = f"formal-{experiment}-seed{seed}"
            root = suite / name
            root.mkdir()
            config = {
                "experiment": experiment,
                "seed": seed,
                "source_sha256": "original",
                "manifest_sha256": "manifest",
                "probability_threshold": 0.5,
                "base_channels": 2,
                "expert_width": 2,
                "router_hidden": 2,
            }
            result = {
                "status": "completed",
                "test_used": False,
                "best_epoch": 1,
                "epochs": 1,
            }
            for file, value in (
                ("configuration.json", config),
                ("result.json", result),
                ("best-validation.json", {"macro_dice": 0.5}),
            ):
                (root / file).write_text(json.dumps(value))
            (root / "best.pt").write_bytes(name.encode())
            formal.append({"name": name})
            audit.append(
                {"run": name, "best_checkpoint_sha256": es.digest(root / "best.pt")}
            )
    for file, value in (
        (
            "suite.json",
            {
                "stage": "training_complete_awaiting_frozen_evaluation",
                "completed": formal,
            },
        ),
        (
            "frozen-protocol.json",
            {"source_sha256": "original", "manifest_sha256": "manifest"},
        ),
        ("training-source-snapshot.json", {}),
        ("training-artifact-audit.json", audit),
    ):
        (suite / file).write_text(json.dumps(value))
    monkeypatch.setattr(es, "require_mps", lambda: None)
    monkeypatch.setattr(es.torch.mps, "empty_cache", lambda: None)
    monkeypatch.setattr(
        es.shutil, "disk_usage", lambda p: SimpleNamespace(free=100_000_000_000)
    )
    monkeypatch.setattr(es, "verify_training_sources", lambda *a: None)
    monkeypatch.setattr(es, "evaluation_sources", lambda p: {})
    monkeypatch.setattr(es, "manifest_sha256", lambda p: "manifest")
    monkeypatch.setattr(es, "load_manifest", lambda *a, **k: {"rows": []})
    monkeypatch.setattr(
        es,
        "training_strata",
        lambda m: {
            "area_fraction_q25": 0.1,
            "area_fraction_q75": 0.3,
            "compactness_q75": 2.0,
        },
    )
    monkeypatch.setattr(
        es, "summarize_evaluations", lambda records, output: {"run_count": len(records)}
    )

    class FakeModel:
        def load_state_dict(self, state, strict):
            assert strict

        def to(self, device):
            return self

        def eval(self):
            return self

    monkeypatch.setattr(es, "build_model", lambda *a: FakeModel())
    monkeypatch.setattr(
        es.torch,
        "load",
        lambda *a, **k: {
            "source_sha256": "original",
            "manifest_sha256": "manifest",
            "epoch": 1,
            "model_state_dict": {},
        },
    )
    events = []

    def evaluate(manifest_, model, config, split, output, thresholds, **kwargs):
        if split == "test":
            assert events.count("val") == 12
            assert (suite / "sealed-test-started.json").exists()
            assert kwargs["authorization"]["test_started"]
            assert thresholds == [16]
        events.append(split)
        if split == "val" and events.count("val") == fail_validation:
            raise RuntimeError("validation failed")
        if split == "val" and events.count("val") == 12 and mutate_before_test:
            (suite / "formal-E0-seed42" / "best.pt").write_bytes(b"mutated")
        output.mkdir(parents=True)
        return {
            "variants": {
                "raw": {"macro_dice": 0.5},
                **{
                    f"bfs_{t}": {"macro_dice": 0.6 if t == 16 else 0.5}
                    for t in thresholds
                },
            }
        }

    monkeypatch.setattr(es, "evaluate_one", evaluate)
    return suite, manifest, tmp_path / "evaluation", events


def test_all_twelve_validation_choices_before_first_test(monkeypatch, tmp_path):
    suite, manifest, output, events = fake_suite(monkeypatch, tmp_path)
    result = es.run_evaluation(suite, manifest, output)
    assert events == ["val"] * 12 + ["test"] * 12
    assert result == {"run_count": 12}
    assert json.loads((output / "progress.json").read_text())["stage"] == "completed"
    with pytest.raises(FileExistsError, match="already started"):
        es.run_evaluation(suite, manifest, tmp_path / "new-evaluation")


def test_failed_validation_never_opens_test(monkeypatch, tmp_path):
    suite, manifest, output, events = fake_suite(
        monkeypatch, tmp_path, fail_validation=3
    )
    with pytest.raises(RuntimeError, match="validation failed"):
        es.run_evaluation(suite, manifest, output)
    assert events == ["val"] * 3
    assert not (suite / "sealed-test-started.json").exists()
    assert (
        json.loads((output / "progress.json").read_text())["stage"]
        == "stopped_on_failure"
    )


def test_tampered_checkpoint_after_validation_blocks_test(monkeypatch, tmp_path):
    suite, manifest, output, events = fake_suite(
        monkeypatch, tmp_path, mutate_before_test=True
    )
    with pytest.raises(ValueError, match="input changed"):
        es.run_evaluation(suite, manifest, output)
    assert events == ["val"] * 12
    assert not (suite / "sealed-test-started.json").exists()
