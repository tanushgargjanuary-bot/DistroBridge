from __future__ import annotations

from pathlib import Path

import pytest

from distrobridge import apps
from distrobridge.containers import ContainerEngine
from distrobridge.registry import Application


def test_native_launch_preserves_argument_boundaries_and_cwd(monkeypatch):
    app = Application(
        "demo", "Demo", "native", artifact_path="/tmp/demo",
        arguments=("saved argument",), working_directory="/tmp",
    )
    monkeypatch.setattr(apps, "get_application", lambda _: app)
    monkeypatch.setattr(apps, "plan_execution", lambda path: "plan")
    captured = {}

    def execute(plan, arguments, **kwargs):
        captured.update(plan=plan, arguments=arguments, kwargs=kwargs)
        return 17

    monkeypatch.setattr(apps, "execute_plan", execute)
    assert apps.launch_application("demo", ["runtime arg", "--flag"]) == 17
    assert captured["arguments"] == ("saved argument", "runtime arg", "--flag")
    assert captured["kwargs"]["cwd"] == Path("/tmp")


def test_container_launch_uses_rootless_backend_and_workdir(monkeypatch):
    app = Application(
        "demo", "Demo", "container", environment="debian-stable",
        executable="/usr/bin/demo", arguments=("saved",), working_directory="/home/demo", terminal=True,
    )
    engine = object()
    monkeypatch.setattr(apps, "get_application", lambda _: app)
    monkeypatch.setattr(apps, "detect_container_engine", lambda: engine)
    captured = {}

    def run(engine_arg, container, executable, arguments, **kwargs):
        captured.update(engine=engine_arg, container=container, executable=executable, arguments=arguments, kwargs=kwargs)
        return 0

    monkeypatch.setattr(apps, "run_application", run)
    assert apps.launch_application("demo", ["extra"]) == 0
    assert captured["executable"] == "/usr/bin/demo"
    assert captured["arguments"] == ("saved", "extra")
    assert captured["kwargs"]["working_directory"] == "/home/demo"
    assert captured["kwargs"]["interactive"] is True


def test_unavailable_application_does_not_launch(monkeypatch):
    app = Application("demo", "Demo", "native", artifact_path="/tmp/demo", installed=False)
    monkeypatch.setattr(apps, "get_application", lambda _: app)
    try:
        apps.launch_application("demo")
    except RuntimeError as exc:
        assert "unavailable" in str(exc)
    else:
        raise AssertionError("Expected unavailable application to be rejected")


def test_apps_list_cli_uses_xdg_registry(tmp_path, monkeypatch, capsys):
    from distrobridge.cli import main

    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    assert main(["apps", "list"]) == 0
    assert capsys.readouterr().out.strip() == "[]"


def test_container_registration_cli_requires_and_accepts_approval(tmp_path, monkeypatch, capsys):
    from distrobridge.cli import main
    from distrobridge.registry import get_application

    engine = ContainerEngine("/usr/bin/podman", "podman", "5.0", True)
    monkeypatch.setattr(apps, "detect_container_engine", lambda: engine)
    monkeypatch.setattr(
        apps, "_inspect",
        lambda engine_arg, container, template: (
            "debian:stable-slim" if template == "{{.Config.Image}}" else "debian"
        ),
    )
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    command = [
        "apps", "register", "--id", "terminal-demo", "--name", "Terminal Demo",
        "--backend", "container", "--environment", "debian-stable",
        "--executable", "/usr/bin/htop", "--terminal",
    ]
    assert main(command) == 1
    assert "Approval required" in capsys.readouterr().err
    assert main([*command, "--yes"]) == 0
    app = get_application("terminal-demo")
    assert app.backend == "container"
    assert app.environment_family == "debian"
    assert app.terminal is True


def test_fedora_container_launch_uses_fedora_backend(monkeypatch):
    app = Application(
        "fedora-demo", "Fedora Demo", "container",
        environment="fedora-apps", environment_family="fedora",
        executable="/usr/bin/demo",
    )
    engine = object()
    captured = {}
    monkeypatch.setattr(apps, "get_application", lambda _: app)
    monkeypatch.setattr(apps, "detect_container_engine", lambda: engine)

    def run(engine_arg, container, executable, arguments, **kwargs):
        captured.update(engine=engine_arg, container=container, executable=executable, kwargs=kwargs)
        return 23

    monkeypatch.setattr(apps, "run_fedora_application", run)
    assert apps.launch_application("fedora-demo") == 23
    assert captured["engine"] is engine
    assert captured["executable"] == "/usr/bin/demo"


def test_container_registration_detects_fedora_from_owned_environment(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    engine = ContainerEngine("/usr/bin/podman", "podman", "5.0", True)
    monkeypatch.setattr(apps, "detect_container_engine", lambda: engine)

    def inspect(engine_arg, container, template):
        if template == "{{.Config.Image}}":
            return "quay.io/fedora/fedora:45"
        if "io.distrobridge.family" in template:
            return "fedora"
        return None

    monkeypatch.setattr(apps, "_inspect", inspect)
    app = apps.register_container(
        "fedora-demo", "Fedora Demo", "fedora-apps", "/usr/bin/demo",
    )
    assert app.environment_family == "fedora"


def test_container_registration_rejects_family_assertion_mismatch(monkeypatch):
    engine = ContainerEngine("/usr/bin/podman", "podman", "5.0", True)
    monkeypatch.setattr(apps, "detect_container_engine", lambda: engine)
    monkeypatch.setattr(
        apps, "_inspect",
        lambda engine, container, template: (
            "quay.io/fedora/fedora:45" if template == "{{.Config.Image}}" else "fedora"
        ),
    )
    with pytest.raises(ValueError, match="does not match"):
        apps.register_container(
            "fedora-demo", "Fedora Demo", "fedora-apps", "/usr/bin/demo",
            environment_family="debian",
        )


def test_container_registration_requires_existing_environment(monkeypatch):
    monkeypatch.setattr(apps, "detect_container_engine", lambda: object())
    monkeypatch.setattr(apps, "_inspect", lambda *args: None)
    with pytest.raises(FileNotFoundError, match="No DistroBridge environment"):
        apps.register_container(
            "missing-demo", "Missing Demo", "missing", "/usr/bin/demo",
        )


def test_container_registration_cli_can_assert_fedora_family(tmp_path, monkeypatch):
    from distrobridge.cli import main
    from distrobridge.registry import get_application

    engine = ContainerEngine("/usr/bin/podman", "podman", "5.0", True)
    monkeypatch.setattr(apps, "detect_container_engine", lambda: engine)
    monkeypatch.setattr(
        apps, "_inspect",
        lambda engine_arg, container, template: (
            "quay.io/fedora/fedora:45" if template == "{{.Config.Image}}" else "fedora"
        ),
    )
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    command = [
        "apps", "register", "--id", "fedora-demo", "--name", "Fedora Demo",
        "--backend", "container", "--environment", "fedora-apps",
        "--family", "fedora", "--executable", "/usr/bin/demo", "--yes",
    ]
    assert main(command) == 0
    assert get_application("fedora-demo").environment_family == "fedora"
