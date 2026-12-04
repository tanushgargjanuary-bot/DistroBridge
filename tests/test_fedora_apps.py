from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from distrobridge import apps
from distrobridge.app_diagnostics import diagnose_application
from distrobridge.containers import ContainerEngine
from distrobridge.registry import Application, get_application, register_application

ENGINE = ContainerEngine("/usr/bin/podman", "podman", "5.0", True)


def test_register_fedora_validates_existing_executable_and_persists(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    monkeypatch.setattr(apps, "detect_container_engine", lambda: ENGINE)
    validated = []
    monkeypatch.setattr(
        apps, "validate_fedora_executable",
        lambda engine, name, executable, working_directory=None: validated.append((engine, name, executable, working_directory)),
    )

    result = apps.register_fedora(
        "fedora-demo", "Fedora Demo", "fedora-apps", "/usr/bin/demo",
        arguments=("--flag", "two words"), working_directory="/opt/demo", terminal=True,
    )
    assert result.backend == "fedora"
    assert result.environment == "fedora-apps"
    assert result.arguments == ("--flag", "two words")
    assert result.terminal is True
    assert validated == [(ENGINE, apps.environment_container_name("fedora-apps"), "/usr/bin/demo", "/opt/demo")]
    assert get_application("fedora-demo") == result


def test_register_fedora_requires_rootless_podman(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    docker = ContainerEngine("/usr/bin/docker", "docker", "27.0", True)
    monkeypatch.setattr(apps, "detect_container_engine", lambda: docker)
    monkeypatch.setattr(
        apps, "validate_fedora_executable",
        lambda *args: (_ for _ in ()).throw(PermissionError("rootless Podman required")),
    )
    with pytest.raises(PermissionError, match="Podman"):
        apps.register_fedora("demo", "Demo", "fedora-apps", "/usr/bin/demo")


def test_fedora_launch_preserves_arguments_workdir_and_terminal(monkeypatch):
    app = Application(
        "fedora-demo", "Fedora Demo", "fedora", environment="fedora-apps",
        executable="/usr/bin/demo", arguments=("--saved",), working_directory="/opt/demo",
        terminal=True,
    )
    monkeypatch.setattr(apps, "get_application", lambda _: app)
    monkeypatch.setattr(apps, "detect_container_engine", lambda: ENGINE)
    captured = {}

    def run(engine, container, executable, arguments, **kwargs):
        captured.update(
            engine=engine, container=container, executable=executable,
            arguments=arguments, kwargs=kwargs,
        )
        return 23

    monkeypatch.setattr(apps, "run_fedora_application", run)
    assert apps.launch_application("fedora-demo", ["two words", "--flag"]) == 23
    assert captured["engine"] == ENGINE
    assert captured["container"] == apps.environment_container_name("fedora-apps")
    assert captured["executable"] == "/usr/bin/demo"
    assert captured["arguments"] == ("--saved", "two words", "--flag")
    assert captured["kwargs"] == {
        "working_directory": "/opt/demo", "interactive": True,
    }


def test_fedora_desktop_launcher_uses_common_registry_entry(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    app = Application(
        "fedora-demo", "Fedora Demo", "fedora", environment="fedora-apps",
        executable="/usr/bin/demo",
    )
    register_application(app)
    updated = apps.install_app_desktop("fedora-demo")
    assert updated.desktop_entry
    wrapper = tmp_path / "xdg" / "distrobridge" / "launchers" / "fedora-demo"
    script = wrapper.read_text(encoding="utf-8")
    assert "apps launch fedora-demo" in script


def test_fedora_diagnostics_report_missing_executable(monkeypatch):
    app = Application(
        "fedora-demo", "Fedora Demo", "fedora", environment="fedora-apps",
        executable="/usr/bin/missing",
    )
    monkeypatch.setattr("distrobridge.app_diagnostics.detect_container_engine", lambda: ENGINE)
    monkeypatch.setattr("distrobridge.app_diagnostics._inspect", lambda *args: "fedora")
    monkeypatch.setattr("distrobridge.app_diagnostics._assert_fedora", lambda *args: None)
    monkeypatch.setattr(
        "distrobridge.app_diagnostics._container",
        lambda *args, **kwargs: subprocess.CompletedProcess(args, 1, "", ""),
    )
    findings = diagnose_application(app)
    assert any(item.code == "FEDORA_EXECUTABLE_MISSING" for item in findings)


def test_fedora_diagnostics_report_wrong_environment_family(monkeypatch):
    app = Application(
        "fedora-demo", "Fedora Demo", "fedora", environment="fedora-apps",
        executable="/usr/bin/demo",
    )
    monkeypatch.setattr("distrobridge.app_diagnostics.detect_container_engine", lambda: ENGINE)
    monkeypatch.setattr("distrobridge.app_diagnostics._inspect", lambda *args: "debian")
    findings = diagnose_application(app)
    assert any(item.code == "FEDORA_ENVIRONMENT_WRONG_FAMILY" for item in findings)


def test_fedora_cli_registration_requires_approval_and_registers(tmp_path, monkeypatch, capsys):
    from distrobridge import cli

    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    app = Application(
        "fedora-demo", "Fedora Demo", "fedora", environment="fedora-apps",
        executable="/usr/bin/demo",
    )
    captured = {}
    monkeypatch.setattr(
        cli, "register_fedora",
        lambda *args, **kwargs: captured.update(args=args, kwargs=kwargs) or app,
    )
    command = [
        "apps", "register", "--backend", "fedora", "--id", "fedora-demo",
        "--name", "Fedora Demo", "--environment", "fedora-apps",
        "--executable", "/usr/bin/demo",
    ]
    assert cli.main(command) == 1
    assert "Approval required" in capsys.readouterr().err
    assert cli.main([*command, "--yes"]) == 0
    assert captured["args"][:4] == (
        "fedora-demo", "Fedora Demo", "fedora-apps", "/usr/bin/demo",
    )


def test_fedora_run_cli_accepts_workdir_and_terminal():
    from distrobridge.cli import _parser

    args = _parser().parse_args([
        "fedora", "run", "--environment", "fedora-apps",
        "--command", "/usr/bin/demo", "--working-directory", "/opt/demo",
        "--terminal", "--", "two words",
    ])
    assert args.command == "fedora"
    assert args.working_directory == "/opt/demo"
    assert args.terminal is True
    assert args.app_args == ["--", "two words"]


def test_fedora_diagnostics_check_working_directory_inside_container(monkeypatch):
    app = Application(
        "fedora-demo", "Fedora Demo", "fedora", environment="fedora-apps",
        executable="/usr/bin/demo", working_directory="/opt/missing",
    )
    monkeypatch.setattr("distrobridge.app_diagnostics.detect_container_engine", lambda: ENGINE)
    monkeypatch.setattr("distrobridge.app_diagnostics._inspect", lambda *args: "fedora")
    monkeypatch.setattr("distrobridge.app_diagnostics._assert_fedora", lambda *args: None)

    def fake_container(engine, *args, timeout=60):
        if args[2:5] == ("test", "-x", "/usr/bin/demo"):
            return subprocess.CompletedProcess(args, 0, "", "")
        if args[2:5] == ("test", "-d", "/opt/missing"):
            return subprocess.CompletedProcess(args, 1, "", "")
        return subprocess.CompletedProcess(args, 0, "", "")

    monkeypatch.setattr("distrobridge.app_diagnostics._container", fake_container)
    findings = diagnose_application(app)
    assert any(item.code == "WORKING_DIRECTORY_MISSING" for item in findings)
