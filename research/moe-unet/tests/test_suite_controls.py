"""Queue tests use fake child processes: never perform model training."""

import json
import sys
from pathlib import Path

import pytest
from moe_unet_research import run_suite


def setup_suite(
    monkeypatch, tmp_path, *, fail_at=None, pilot_only=False, changed_at=None
):
    output = tmp_path / "suite"
    manifest = tmp_path / "manifest.json"
    manifest.write_text("{}")
    arguments = ["run_suite", "--manifest", str(manifest), "--output", str(output)]
    if pilot_only:
        arguments += ["--pilot-only"]
    monkeypatch.setattr(sys, "argv", arguments)
    monkeypatch.setattr(run_suite, "load_manifest", lambda *a, **k: {})
    monkeypatch.setattr(run_suite, "manifest_sha256", lambda p: "manifest")
    calls = []
    fingerprints = [0]

    def fingerprint():
        fingerprints[0] += 1
        return "changed" if changed_at and fingerprints[0] >= changed_at else "source"

    monkeypatch.setattr(run_suite, "source_fingerprint", fingerprint)

    class Child:
        def __init__(self, command, **kwargs):
            calls.append(command)
            self.stdout = iter(())
            self.code = 1 if len(calls) == fail_at else 0
            directory = Path(command[command.index("--output") + 1])
            directory.mkdir()
            if self.code == 0:
                (directory / "result.json").write_text(
                    json.dumps({"status": "completed", "test_used": False})
                )

        def wait(self):
            return self.code

    monkeypatch.setattr(run_suite.subprocess, "Popen", Child)
    return output, calls


def test_pilots_precede_all_twelve_formal_runs(monkeypatch, tmp_path):
    output, calls = setup_suite(monkeypatch, tmp_path)
    run_suite.main()
    assert len(calls) == 16
    assert all("--pilot" in c for c in calls[:4])
    assert all("--pilot" not in c for c in calls[4:])
    state = json.loads((output / "suite.json").read_text())
    assert len(state["completed"]) == 16
    assert state["stage"] == "training_complete_awaiting_frozen_evaluation"


def test_failed_pilot_prevents_formal_runs(monkeypatch, tmp_path):
    output, calls = setup_suite(monkeypatch, tmp_path, fail_at=3)
    with pytest.raises(RuntimeError, match="failed with exit"):
        run_suite.main()
    assert len(calls) == 3
    assert all("--pilot" in c for c in calls)
    state = json.loads((output / "suite.json").read_text())
    assert state["stage"] == "stopped_on_failure"
    assert len(state["completed"]) == 2


def test_source_change_stops_queue(monkeypatch, tmp_path):
    output, calls = setup_suite(monkeypatch, tmp_path, changed_at=3)
    with pytest.raises(RuntimeError, match="Frozen training source"):
        run_suite.main()
    assert len(calls) == 1
    assert (
        json.loads((output / "suite.json").read_text())["stage"] == "stopped_on_failure"
    )


def test_pilot_only_never_runs_formal(monkeypatch, tmp_path):
    output, calls = setup_suite(monkeypatch, tmp_path, pilot_only=True)
    run_suite.main()
    assert len(calls) == 4
    assert json.loads((output / "suite.json").read_text())["stage"] == "pilot_complete"


def test_existing_output_is_never_overwritten(monkeypatch, tmp_path):
    output, calls = setup_suite(monkeypatch, tmp_path)
    output.mkdir()
    marker = output / "marker"
    marker.write_text("old")
    with pytest.raises(FileExistsError):
        run_suite.main()
    assert not calls
    assert marker.read_text() == "old"
