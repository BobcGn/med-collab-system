"""Synthetic control tests: no real-data scoring or training."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
import torch
import yaml
from moe_unet_research.resources import model_resources, source_fingerprint
from moe_unet_research.train import pilot_ids, save_json, validate, write_rows
from torch import nn


def test_configs_differ_only_by_experiment():
    root = Path(__file__).resolve().parents[1] / "configs"
    values = [yaml.safe_load(path.read_text()) for path in sorted(root.glob("*.yaml"))]
    experiments = {v.pop("experiment") for v in values}
    assert experiments == {"E0", "E1", "E2", "E3"}
    assert all(v == values[0] for v in values)
    assert values[0]["max_epochs"] == 30
    assert values[0]["patience"] == 8
    assert values[0]["device"] == "mps"


def test_pilot_does_not_select_test_or_split_case():
    rows = []
    for split in ("train", "val", "test"):
        for label in ("benign", "malignant"):
            for case in range(6):
                for view in ("l", "r"):
                    rows.append(
                        {
                            "id": f"{split}_{label}_{case}_{view}",
                            "split": split,
                            "pathology": label,
                            "case": f"{split}_{label}_{case}",
                        }
                    )
    manifest = {"rows": rows}
    selected = pilot_ids(manifest, "train", 4)
    assert len(selected) == 16
    assert all(id_.startswith("train") for id_ in selected)
    assert selected == pilot_ids(manifest, "train", 4)
    for id_ in selected:
        assert id_[:-1] + ("r" if id_[-1] == "l" else "l") in selected


def test_validation_rejects_test_before_model_access():
    with pytest.raises(ValueError, match="val split"):
        validate(None, SimpleNamespace(split="test"), None, None, 0.5)


def test_nonfinite_json_is_not_accepted(tmp_path):
    with pytest.raises(ValueError):
        save_json(tmp_path / "bad.json", {"value": float("nan")})
    assert not (tmp_path / "bad.json").exists()


def test_json_and_rows_output(tmp_path):
    path = tmp_path / "result.json"
    save_json(path, {"value": 1})
    assert json.loads(path.read_text()) == {"value": 1}
    assert not path.with_suffix(".json.tmp").exists()
    write_rows(tmp_path / "rows.csv", [{"id": "a", "dice": 0.0}])
    assert "a,0.0" in (tmp_path / "rows.csv").read_text()
    with pytest.raises(ValueError):
        write_rows(tmp_path / "empty.csv", [])


def test_profile_count_and_hook_cleanup():
    model = nn.Conv2d(1, 1, 3, padding=1)
    r = model_resources(model, 4, torch.device("cpu"))
    assert r["parameters"] == 10
    assert r["conv_linear_macs_per_image"] == 144
    assert r["conv_linear_flops_per_image"] == 288
    assert r["inference_ms_batch1"] > 0
    assert not model._forward_hooks


def test_source_fingerprint_detects_configuration_changes(tmp_path):
    package = tmp_path / "moe_unet_research"
    configs = tmp_path / "configs"
    package.mkdir()
    configs.mkdir()
    (package / "x.py").write_text("x=1")
    path = configs / "x.yaml"
    path.write_text("x: 1")
    first = source_fingerprint(tmp_path)
    assert first == source_fingerprint(tmp_path)
    path.write_text("x: 2")
    assert first != source_fingerprint(tmp_path)
