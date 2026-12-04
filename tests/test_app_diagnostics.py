from __future__ import annotations

import json

from distrobridge.app_diagnostics import (
    diagnose_application,
    diagnose_registry,
    repair_plan,
)
from distrobridge.registry import Application


def test_missing_native_artifact_is_diagnosed_without_execution(tmp_path):
    app = Application("missing", "Missing", "native", artifact_path=str(tmp_path / "gone"))
    findings = diagnose_application(app)
    assert any(item.code == "NATIVE_ARTIFACT_MISSING" for item in findings)
    assert findings[0].repairable is False
    assert not (tmp_path / "gone").exists()


def test_missing_working_directory_and_desktop_entry_are_reported(tmp_path):
    app = Application(
        "demo", "Demo", "native", artifact_path=str(tmp_path / "missing-app"),
        working_directory=str(tmp_path / "missing-dir"),
        desktop_entry=str(tmp_path / "missing.desktop"),
    )
    codes = {item.code for item in diagnose_application(app)}
    assert {"WORKING_DIRECTORY_MISSING", "DESKTOP_ENTRY_MISSING", "NATIVE_ARTIFACT_MISSING"} <= codes


def test_uninstalled_desktop_entry_is_a_safe_repair_plan(tmp_path):
    payload = tmp_path / "demo"
    payload.write_text("placeholder", encoding="utf-8")
    app = Application("demo", "Demo", "native", artifact_path=str(payload))
    findings = diagnose_application(app)
    plan = repair_plan(findings)
    assert any(item["code"] == "DESKTOP_ENTRY_NOT_INSTALLED" for item in plan)
    assert all(item["safe_to_automate"] for item in plan)


def test_corrupt_registry_is_reported_and_preserved(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    target = tmp_path / "distrobridge" / "apps.json"
    target.parent.mkdir()
    target.write_text("{broken", encoding="utf-8")
    findings = diagnose_registry()
    assert findings[0].code == "REGISTRY_UNREADABLE"
    assert target.read_text(encoding="utf-8") == "{broken"


def test_finding_has_stable_machine_readable_fields(tmp_path):
    app = Application("missing", "Missing", "native", artifact_path=str(tmp_path / "gone"))
    item = diagnose_application(app)[0]
    payload = json.loads(json.dumps(item.__dict__))
    assert payload["diagnosable"] is True
    assert payload["requires_user_action"] is True


def test_fedora_container_diagnostics_validate_family_and_executable(monkeypatch):
    import subprocess

    from distrobridge import app_diagnostics
    from distrobridge.containers import ContainerEngine

    engine = ContainerEngine("/usr/bin/podman", "podman", "5.0", True)
    monkeypatch.setattr(app_diagnostics, "detect_container_engine", lambda: engine)
    monkeypatch.setattr(
        app_diagnostics, "_inspect",
        lambda engine_arg, name, template: (
            "quay.io/fedora/fedora:45" if template == "{{.Config.Image}}"
            else "fedora" if "io.distrobridge.family" in template
            else "true"
        ),
    )

    def fake_container(engine_arg, *args, timeout=30):
        output = "ID=fedora\n" if any("os-release" in str(arg) for arg in args) else ""
        return subprocess.CompletedProcess(args, 0, output, "")

    monkeypatch.setattr(app_diagnostics, "_container", fake_container)
    monkeypatch.setattr(
        app_diagnostics, "_session_metadata",
        lambda *args: {"wayland": "false", "pipewire": "false"},
    )
    app = Application(
        "fedora-demo", "Fedora Demo", "container",
        environment="fedora-apps", environment_family="fedora",
        executable="/usr/bin/demo",
    )
    codes = {finding.code for finding in diagnose_application(app)}
    assert "CONTAINER_FAMILY_MISMATCH" not in codes
    assert "CONTAINER_EXECUTABLE_MISSING" not in codes


def test_fedora_container_diagnostics_report_family_mismatch(monkeypatch):
    from distrobridge import app_diagnostics
    from distrobridge.containers import ContainerEngine

    engine = ContainerEngine("/usr/bin/podman", "podman", "5.0", True)
    monkeypatch.setattr(app_diagnostics, "detect_container_engine", lambda: engine)
    monkeypatch.setattr(
        app_diagnostics, "_inspect",
        lambda engine_arg, name, template: (
            "quay.io/debian:stable" if template == "{{.Config.Image}}"
            else "debian"
        ),
    )
    app = Application(
        "fedora-demo", "Fedora Demo", "container",
        environment="fedora-apps", environment_family="fedora",
        executable="/usr/bin/demo",
    )
    codes = {finding.code for finding in diagnose_application(app)}
    assert "CONTAINER_FAMILY_MISMATCH" in codes


def test_fedora_diagnostics_detect_stale_forwarded_session(monkeypatch):
    import subprocess

    from distrobridge import app_diagnostics
    from distrobridge.containers import ContainerEngine

    engine = ContainerEngine("/usr/bin/podman", "podman", "5.0", True)
    monkeypatch.setattr(app_diagnostics, "detect_container_engine", lambda: engine)
    monkeypatch.setattr(
        app_diagnostics, "_inspect",
        lambda engine_arg, name, template: (
            "quay.io/fedora/fedora:45" if template == "{{.Config.Image}}"
            else "fedora" if "io.distrobridge.family" in template
            else "true"
        ),
    )
    monkeypatch.setattr(
        app_diagnostics, "_container",
        lambda engine_arg, *args, timeout=30: subprocess.CompletedProcess(
            args, 0, "ID=fedora\n" if "os-release" in " ".join(args) else "", "",
        ),
    )
    monkeypatch.setattr(
        app_diagnostics, "_session_metadata",
        lambda *args: {"wayland": "true", "pipewire": "false"},
    )
    monkeypatch.setattr(
        app_diagnostics, "_validate_forwarded_session",
        lambda *args: (_ for _ in ()).throw(RuntimeError("host session changed")),
    )
    app = Application(
        "fedora-demo", "Fedora Demo", "container",
        environment="fedora-apps", environment_family="fedora",
        executable="/usr/bin/demo",
    )
    codes = {finding.code for finding in diagnose_application(app)}
    assert "FEDORA_SESSION_STALE" in codes


def test_fedora_working_directory_is_checked_inside_container(monkeypatch):
    import subprocess

    from distrobridge import app_diagnostics
    from distrobridge.containers import ContainerEngine

    engine = ContainerEngine("/usr/bin/podman", "podman", "5.0", True)
    monkeypatch.setattr(app_diagnostics, "detect_container_engine", lambda: engine)
    monkeypatch.setattr(
        app_diagnostics, "_inspect",
        lambda engine_arg, name, template: (
            "quay.io/fedora/fedora:45" if template == "{{.Config.Image}}"
            else "fedora" if "io.distrobridge.family" in template
            else "true"
        ),
    )
    monkeypatch.setattr(
        app_diagnostics, "_container",
        lambda engine_arg, *args, timeout=30: subprocess.CompletedProcess(
            args, 0, "ID=fedora\n" if "os-release" in " ".join(args) else "", "",
        ),
    )
    monkeypatch.setattr(
        app_diagnostics, "_session_metadata",
        lambda *args: {"wayland": "false", "pipewire": "false"},
    )
    app = Application(
        "fedora-demo", "Fedora Demo", "container",
        environment="fedora-apps", environment_family="fedora",
        executable="/usr/bin/demo", working_directory="/opt/app",
    )
    codes = {finding.code for finding in diagnose_application(app)}
    assert "WORKING_DIRECTORY_MISSING" not in codes
