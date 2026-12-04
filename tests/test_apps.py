from __future__ import annotations

from pathlib import Path

from distrobridge import apps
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
    assert app.terminal is True
