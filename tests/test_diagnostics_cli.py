from __future__ import annotations

import json
from pathlib import Path

from distrobridge.cli import main
from distrobridge.registry import Application, register_application


def test_apps_diagnose_json_and_repair_plan(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    app = Application("demo", "Demo", "native", artifact_path=str(tmp_path / "missing"))
    register_application(app)
    assert main(["apps", "diagnose", "demo", "--json"]) == 0
    findings = json.loads(capsys.readouterr().out)
    assert any(item["code"] == "NATIVE_ARTIFACT_MISSING" for item in findings)
    assert main(["apps", "repair-plan", "demo"]) == 0
    plan = json.loads(capsys.readouterr().out)
    assert "repair_plan" in plan


def test_repair_requires_approval_and_existing_native_payload(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    payload = tmp_path / "demo.jar"
    payload.write_bytes(b"not-a-valid-jar")
    app = Application("demo", "Demo", "native", artifact_path=str(payload))
    register_application(app)
    assert main(["apps", "repair", "demo"]) == 1
    assert "Approval required" in capsys.readouterr().err


def test_repair_does_not_overwrite_missing_payload_registration(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    app = Application("demo", "Demo", "native", artifact_path=str(tmp_path / "gone"))
    register_application(app)
    assert main(["apps", "repair", "demo", "--yes"]) == 2
    assert "payload must exist" in capsys.readouterr().err
