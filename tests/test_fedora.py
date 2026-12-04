from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from distrobridge.containers import ContainerEngine
from distrobridge.fedora import (
    DEFAULT_FEDORA_IMAGE,
    create_fedora_environment,
    install_rpm,
    rpm_package_executables,
    run_fedora_application,
)
from distrobridge.session import HostSession

ENGINE = ContainerEngine("/usr/bin/podman", "podman", "5.0", True)


def _disable_session_forwarding(monkeypatch):
    monkeypatch.setattr(
        "distrobridge.fedora._session_metadata",
        lambda *args: {"wayland": "false", "pipewire": "false"},
    )
    monkeypatch.setattr(
        "distrobridge.fedora._validate_forwarded_session",
        lambda *args: (65534, 65534, "", []),
    )


def test_create_fedora_environment_requires_approval():
    with pytest.raises(PermissionError, match="approval"):
        create_fedora_environment(ENGINE, "fedora-test")


def test_create_fedora_environment_requires_rootless_podman():
    docker = ContainerEngine("/usr/bin/docker", "docker", "27.0", True)
    with pytest.raises(PermissionError, match="Podman"):
        create_fedora_environment(docker, "fedora-test", approved=True)


def test_create_fedora_environment_uses_restricted_rootless_container(monkeypatch):
    calls = []

    def fake_container(engine, *args, timeout=60):
        calls.append(args)
        return subprocess.CompletedProcess(args, 0, "container-id", "")

    monkeypatch.setattr("distrobridge.fedora._inspect", lambda *args: None)
    monkeypatch.setattr("distrobridge.fedora._container", fake_container)
    monkeypatch.setattr("distrobridge.fedora._assert_fedora", lambda *args: None)
    result = create_fedora_environment(ENGINE, "fedora-test", approved=True)
    command = calls[0]
    assert command[0] == "run"
    assert "--security-opt=no-new-privileges" in command
    assert "--cap-drop=ALL" in command
    assert "--privileged" not in command
    assert "--userns=keep-id" in command
    assert "--network=slirp4netns" in command
    assert "io.distrobridge.family=fedora" in command
    assert DEFAULT_FEDORA_IMAGE in command
    assert result.image == DEFAULT_FEDORA_IMAGE
    assert result.family == "fedora"


def test_create_fedora_environment_rejects_unsafe_image(monkeypatch):
    monkeypatch.setattr("distrobridge.fedora._inspect", lambda *args: None)
    with pytest.raises(ValueError, match="image"):
        create_fedora_environment(ENGINE, "fedora-test", "bad image", approved=True)


def test_install_rpm_requires_approval(tmp_path: Path):
    package = tmp_path / "demo.rpm"
    package.write_bytes(b"rpm")
    with pytest.raises(PermissionError, match="approval"):
        install_rpm(ENGINE, "container", package)


def test_install_rpm_runs_dnf_only_inside_fedora_and_cleans_payload(tmp_path, monkeypatch):
    package = tmp_path / "demo.rpm"
    package.write_bytes(b"rpm")
    calls = []

    def fake_container(engine, *args, timeout=60):
        calls.append(args)
        return subprocess.CompletedProcess(args, 0, "", "")

    monkeypatch.setattr("distrobridge.fedora._assert_fedora", lambda *args: None)
    monkeypatch.setattr("distrobridge.fedora._container", fake_container)
    install_rpm(ENGINE, "container", package, approved=True)
    assert calls[0][0] == "cp"
    dnf = next(call for call in calls if "dnf" in call)
    assert dnf[:3] == ("exec", "container", "dnf")
    assert "--setopt=install_weak_deps=False" in dnf
    assert calls[-1][0:5] == ("exec", "container", "rm", "-f", "/tmp/distrobridge-package.rpm")


def test_install_rpm_reports_partial_dnf_failure(tmp_path, monkeypatch):
    package = tmp_path / "demo.rpm"
    package.write_bytes(b"rpm")
    calls = []

    def fake_container(engine, *args, timeout=60):
        calls.append(args)
        if "dnf" in args:
            return subprocess.CompletedProcess(args, 1, "", "solver failed")
        return subprocess.CompletedProcess(args, 0, "", "")

    monkeypatch.setattr("distrobridge.fedora._assert_fedora", lambda *args: None)
    monkeypatch.setattr("distrobridge.fedora._container", fake_container)
    with pytest.raises(RuntimeError, match="partial DNF changes"):
        install_rpm(ENGINE, "container", package, approved=True)
    assert calls[-1][0:5] == ("exec", "container", "rm", "-f", "/tmp/distrobridge-package.rpm")


def test_rpm_executable_discovery_is_path_restricted(monkeypatch):
    calls = []

    def fake_container(engine, *args, timeout=60):
        calls.append(args)
        if args[2:4] == ("rpm", "-ql"):
            return subprocess.CompletedProcess(
                args, 0, "/usr/bin/demo\n/etc/demo.conf\n/opt/demo/run\n", "",
            )
        return subprocess.CompletedProcess(args, 0 if args[-1] == "/usr/bin/demo" else 1, "", "")

    monkeypatch.setattr("distrobridge.fedora._assert_fedora", lambda *args: None)
    monkeypatch.setattr("distrobridge.fedora._container", fake_container)
    assert rpm_package_executables(ENGINE, "container", "demo") == ["/usr/bin/demo"]


def test_fedora_run_rejects_unsafe_executable(monkeypatch):
    monkeypatch.setattr("distrobridge.fedora._assert_fedora", lambda *args: None)
    with pytest.raises(ValueError, match="absolute path"):
        run_fedora_application(ENGINE, "container", "/etc/passwd")


def test_fedora_run_uses_unprivileged_user(monkeypatch):
    calls = []

    def fake_run(command, **kwargs):
        calls.append(command)
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr("distrobridge.fedora._assert_fedora", lambda *args: None)
    _disable_session_forwarding(monkeypatch)
    monkeypatch.setattr("distrobridge.fedora.subprocess.run", fake_run)
    assert run_fedora_application(
        ENGINE, "container", "/usr/bin/demo", ["--version"],
    ) == 0
    command = calls[0]
    assert command[command.index("--user") + 1] == "65534:65534"
    assert "--privileged" not in command


def test_fedora_remove_requires_fedora_ownership_label(monkeypatch):
    from distrobridge.fedora import remove_fedora_environment

    monkeypatch.setattr("distrobridge.fedora._inspect", lambda *args: "debian")
    with pytest.raises(RuntimeError, match="not marked"):
        remove_fedora_environment(ENGINE, "fedora-test", approved=True)


def test_fedora_install_rejects_docker_even_when_rootless(tmp_path, monkeypatch):
    package = tmp_path / "demo.rpm"
    package.write_bytes(b"rpm")
    docker = ContainerEngine("/usr/bin/docker", "docker", "27.0", True)
    with pytest.raises(PermissionError, match="Podman"):
        install_rpm(docker, "container", package, approved=True)


def test_fedora_run_rejects_docker_even_when_rootless(monkeypatch):
    docker = ContainerEngine("/usr/bin/docker", "docker", "27.0", True)
    with pytest.raises(PermissionError, match="Podman"):
        run_fedora_application(docker, "container", "/usr/bin/demo")


def test_fedora_assertion_requires_ownership_label(monkeypatch):
    from distrobridge.fedora import _assert_fedora

    monkeypatch.setattr("distrobridge.fedora._inspect", lambda *args: "debian")
    with pytest.raises(RuntimeError, match="DistroBridge Fedora"):
        _assert_fedora(ENGINE, "container")


def test_fedora_creation_adds_only_requested_session_sockets(tmp_path, monkeypatch):
    runtime = tmp_path / "runtime"
    runtime.mkdir()
    session = HostSession(
        1000, 1000, runtime, "wayland-0",
        runtime / "wayland-0", runtime / "pipewire-0",
    )
    monkeypatch.setattr("distrobridge.fedora.discover_host_session", lambda **kwargs: session)
    monkeypatch.setattr("distrobridge.fedora._inspect", lambda *args: None)
    monkeypatch.setattr("distrobridge.fedora._assert_fedora", lambda *args: None)
    monkeypatch.setattr(
        "distrobridge.fedora._session_metadata",
        lambda *args: {
            "wayland": "true", "pipewire": "false", "uid": "1000", "gid": "1000",
            "runtime_dir": str(runtime), "wayland_display": "wayland-0",
        },
    )
    monkeypatch.setattr(
        "distrobridge.fedora._validate_forwarded_session",
        lambda *args: (65534, 65534, "/run/user/65534", []),
    )
    calls = []

    def fake_container(engine, *args, timeout=60):
        calls.append(args)
        return subprocess.CompletedProcess(args, 0, "container-id", "")

    monkeypatch.setattr("distrobridge.fedora._container", fake_container)
    environment = create_fedora_environment(
        ENGINE, "fedora-desktop", approved=True, wayland=True,
    )
    command = calls[0]
    assert "--userns=keep-id:uid=65534,gid=65534" in command
    assert "--tmpfs" in command
    assert f"type=glob,src={runtime / 'wayland-0'},destination=/run/user/65534" in command
    assert not any(str(runtime / "pipewire-0") in arg for arg in command)
    assert "io.distrobridge.session.wayland=true" in command
    assert "io.distrobridge.session.pipewire=false" in command
    assert environment.wayland is True
    assert environment.pipewire is False


def test_fedora_existing_environment_rejects_forwarding_setting_change(monkeypatch):
    monkeypatch.setattr(
        "distrobridge.fedora.discover_host_session",
        lambda **kwargs: object(),
    )
    monkeypatch.setattr(
        "distrobridge.fedora._inspect",
        lambda engine, name, template: "true" if template == "{{.State.Running}}" else "image",
    )
    monkeypatch.setattr(
        "distrobridge.fedora._session_metadata",
        lambda *args: {"wayland": "false", "pipewire": "false"},
    )
    with pytest.raises(RuntimeError, match="different Wayland"):
        create_fedora_environment(
            ENGINE, "fedora-desktop", approved=True, wayland=True,
        )


def test_fedora_run_passes_wayland_and_pipewire_environment(monkeypatch):
    calls = []

    def fake_run(command, **kwargs):
        calls.append(command)
        return subprocess.CompletedProcess(command, 0)

    metadata = {
        "wayland": "true", "pipewire": "true",
        "wayland_display": "wayland-1",
    }
    monkeypatch.setattr("distrobridge.fedora._assert_fedora", lambda *args: None)
    monkeypatch.setattr("distrobridge.fedora._session_metadata", lambda *args: metadata)
    monkeypatch.setattr(
        "distrobridge.fedora._validate_forwarded_session",
        lambda *args: (65534, 65534, "/run/user/65534", []),
    )
    monkeypatch.setattr("distrobridge.fedora.subprocess.run", fake_run)
    assert run_fedora_application(ENGINE, "container", "/usr/bin/demo") == 0
    command = calls[0]
    assert command[command.index("--user") + 1] == "65534:65534"
    env_index = command.index("env")
    assert "XDG_RUNTIME_DIR=/run/user/65534" in command[env_index + 1:]
    assert "WAYLAND_DISPLAY=wayland-1" in command[env_index + 1:]
    assert "PIPEWIRE_REMOTE=pipewire-0" in command[env_index + 1:]


def test_fedora_run_refuses_stale_session_before_execution(monkeypatch):
    monkeypatch.setattr("distrobridge.fedora._assert_fedora", lambda *args: None)
    monkeypatch.setattr(
        "distrobridge.fedora._session_metadata",
        lambda *args: {"wayland": "true", "pipewire": "false"},
    )
    monkeypatch.setattr(
        "distrobridge.fedora._validate_forwarded_session",
        lambda *args: (_ for _ in ()).throw(RuntimeError("session changed")),
    )
    with pytest.raises(RuntimeError, match="session changed"):
        run_fedora_application(ENGINE, "container", "/usr/bin/demo")


def test_fedora_cli_accepts_explicit_wayland_and_pipewire_flags():
    from distrobridge.cli import _parser

    args = _parser().parse_args([
        "fedora", "create", "fedora-desktop", "--wayland", "--pipewire",
    ])
    assert args.fedora_action == "create"
    assert args.wayland is True
    assert args.pipewire is True


def test_fedora_cli_creation_passes_only_requested_session_flags(monkeypatch, capsys):
    from distrobridge import cli
    from distrobridge.containers import Environment

    captured = {}
    monkeypatch.setattr(cli, "_container_engine", lambda: ENGINE)
    monkeypatch.setattr(cli, "_approve", lambda *args: True)

    def create(engine, name, image, **kwargs):
        captured.update(engine=engine, name=name, image=image, kwargs=kwargs)
        return Environment(name, "container", image, True, True, False, "fedora")

    monkeypatch.setattr(cli, "create_fedora_environment", create)
    assert cli.main([
        "fedora", "create", "fedora-desktop", "--wayland", "--yes",
    ]) == 0
    assert captured["kwargs"] == {
        "approved": True, "wayland": True, "pipewire": None,
    }
    assert '"wayland": true' in capsys.readouterr().out


def test_fedora_creation_rejects_rootful_podman():
    rootful = ContainerEngine("/usr/bin/podman", "podman", "5.0", False)
    with pytest.raises(PermissionError, match="rootful"):
        create_fedora_environment(rootful, "fedora-test", approved=True)


def test_fedora_pipewire_only_mount_does_not_expose_wayland(tmp_path, monkeypatch):
    runtime = tmp_path / "runtime"
    runtime.mkdir()
    session = HostSession(
        1000, 1000, runtime, None, None, runtime / "pipewire-0",
    )
    monkeypatch.setattr("distrobridge.fedora.discover_host_session", lambda **kwargs: session)
    monkeypatch.setattr("distrobridge.fedora._inspect", lambda *args: None)
    monkeypatch.setattr("distrobridge.fedora._assert_fedora", lambda *args: None)
    monkeypatch.setattr(
        "distrobridge.fedora._session_metadata",
        lambda *args: {
            "wayland": "false", "pipewire": "true", "uid": "1000", "gid": "1000",
            "runtime_dir": str(runtime), "wayland_display": "",
        },
    )
    monkeypatch.setattr(
        "distrobridge.fedora._validate_forwarded_session",
        lambda *args: (65534, 65534, "/run/user/65534", []),
    )
    calls = []

    def fake_container(engine, *args, timeout=60):
        calls.append(args)
        return subprocess.CompletedProcess(args, 0, "container-id", "")

    monkeypatch.setattr("distrobridge.fedora._container", fake_container)
    environment = create_fedora_environment(
        ENGINE, "fedora-audio", approved=True, pipewire=True,
    )
    command = calls[0]
    assert f"type=glob,src={runtime / 'pipewire-0'},destination=/run/user/65534" in command
    assert not any("wayland-0" in arg for arg in command)
    assert environment.wayland is False
    assert environment.pipewire is True
