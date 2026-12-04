from __future__ import annotations

import json
import zipfile
from pathlib import Path

from distrobridge.cli import main
from distrobridge import apps


def _jar(path: Path) -> Path:
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(
            "META-INF/MANIFEST.MF",
            "Manifest-Version: 1.0\nMain-Class: example.Main\n\n",
        )
    return path


def test_end_to_end_native_application_management(tmp_path, monkeypatch, capsys):
    data_home = tmp_path / "xdg"
    monkeypatch.setenv("XDG_DATA_HOME", str(data_home))
    artifact = _jar(tmp_path / "demo.jar")

    assert main([
        "apps", "register", "--id", "workflow-demo", "--name", "Workflow Demo",
        "--path", str(artifact), "--yes",
    ]) == 0
    capsys.readouterr()

    assert main(["apps", "diagnose", "workflow-demo"]) == 0
    diagnostics = json.loads(capsys.readouterr().out)
    assert isinstance(diagnostics, list)

    assert main(["apps", "desktop-install", "workflow-demo", "--yes"]) == 0
    registered = json.loads(capsys.readouterr().out)
    desktop_entry = Path(registered["desktop_entry"])
    assert desktop_entry.is_file()

    monkeypatch.setattr(apps, "plan_execution", lambda path: "test-plan")
    captured = {}

    def fake_execute(plan, arguments, **kwargs):
        captured.update(plan=plan, arguments=arguments, kwargs=kwargs)
        return 23

    monkeypatch.setattr(apps, "execute_plan", fake_execute)
    assert main(["apps", "launch", "workflow-demo", "--", "two words", "--flag"]) == 23
    assert captured["arguments"] == ("two words", "--flag")

    assert main(["apps", "remove", "workflow-demo", "--yes"]) == 0
    assert not desktop_entry.exists()
    assert artifact.is_file()


def test_doctor_json_is_valid_machine_readable_output(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    assert main(["doctor", "--json"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert "host" in result
    assert "findings" in result
