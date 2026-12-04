from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from distrobridge.containers import ContainerEngine, environment_container_name
from distrobridge.fedora import (
    DEFAULT_FEDORA_IMAGE,
    create_fedora_environment,
    install_rpm,
    rpm_package_executables,
    run_fedora_application,
)
from distrobridge.session import HostSession

ENGINE = ContainerEngine("/usr/bin/podman", "podman", "5.0", True)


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
    monkeypatch.setattr(
        "distrobridge.fedora._session_metadata",
        lambda *args: {"wayland": "false", "pipewire": "false"},
    )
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



def test_create_fedora_environment_mounts_only_requested_session_sockets(tmp_path, monkeypatch):
    runtime = tmp_path / "runtime"
    wayland_socket = runtime / "wayland-test"
    pipewire_socket = runtime / "pipewire-0"
    session = HostSession(
        1000, 1000, runtime, "wayland-test", wayland_socket, pipewire_socket,
    )
    calls = []

    def fake_container(engine, *args, timeout=60):
        calls.append(args)
        return subprocess.CompletedProcess(args, 0, "", "")

    metadata = {
        "wayland": "true",
        "pipewire": "true",
        "uid": "1000",
        "gid": "1000",
        "runtime_dir": str(runtime),
        "wayland_display": "wayland-test",
    }
    monkeypatch.setattr("distrobridge.fedora._inspect", lambda *args: None)
    monkeypatch.setattr("distrobridge.fedora._assert_fedora", lambda *args: None)
    monkeypatch.setattr("distrobridge.fedora._container", fake_container)
    monkeypatch.setattr("distrobridge.fedora.discover_host_session", lambda **kwargs: session)
    monkeypatch.setattr("distrobridge.fedora._session_metadata", lambda *args: metadata)
    monkeypatch.setattr(
        "distrobridge.fedora._validate_forwarded_session",
        lambda *args: (65534, 65534, "/run/user/65534", []),
    )

    environment = create_fedora_environment(
        ENGINE, "fedora-desktop", approved=True, wayland=True, pipewire=True,
    )
    command = calls[0]
    assert "--userns=keep-id:uid=65534,gid=65534" in command
    assert command[command.index("--tmpfs") + 1].startswith("/run/user/65534:")
    mounts = [
        command[index + 1]
        for index, value in enumerate(command[:-1])
        if value == "--mount"
    ]
    assert mounts == [
        f"type=glob,src={wayland_socket},destination=/run/user/65534",
        f"type=glob,src={pipewire_socket},destination=/run/user/65534",
    ]
    assert str(runtime) not in " ".join(mounts)
    assert any("chown" in call for call in calls)
    assert environment.wayland is True
    assert environment.pipewire is True
    assert environment.family == "fedora"


def test_fedora_launch_passes_only_requested_session_variables(monkeypatch):
    calls = []

    def fake_run(command, **kwargs):
        calls.append(command)
        return subprocess.CompletedProcess(command, 0)

    metadata = {
        "wayland": "true",
        "pipewire": "true",
        "uid": "1000",
        "gid": "1000",
        "runtime_dir": "/run/user/1000",
        "wayland_display": "wayland-0",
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
    assert "XDG_RUNTIME_DIR=/run/user/65534" in command
    assert "WAYLAND_DISPLAY=wayland-0" in command
    assert "PIPEWIRE_REMOTE=pipewire-0" in command
    assert not any("DBUS_SESSION_BUS_ADDRESS" in item for item in command)


def test_fedora_session_cli_flags_are_optional_and_explicit():
    from distrobridge.cli import _parser

    create = _parser().parse_args(["fedora", "create", "desktop", "--wayland"])
    assert create.wayland is True
    assert create.pipewire is None
    install = _parser().parse_args(["fedora", "install", "demo.rpm", "--pipewire"])
    assert install.wayland is None
    assert install.pipewire is True


def test_fedora_creation_removes_container_when_session_validation_fails(tmp_path, monkeypatch):
    runtime = tmp_path / "runtime"
    session = HostSession(1000, 1000, runtime, "wayland-test", runtime / "wayland-test", None)
    calls = []

    def fake_container(engine, *args, timeout=60):
        calls.append(args)
        return subprocess.CompletedProcess(args, 0, "", "")

    metadata = {
        "wayland": "true",
        "pipewire": "false",
        "uid": "1000",
        "gid": "1000",
        "runtime_dir": str(runtime),
        "wayland_display": "wayland-test",
    }
    monkeypatch.setattr("distrobridge.fedora._inspect", lambda *args: None)
    monkeypatch.setattr("distrobridge.fedora._assert_fedora", lambda *args: None)
    monkeypatch.setattr("distrobridge.fedora._container", fake_container)
    monkeypatch.setattr("distrobridge.fedora.discover_host_session", lambda **kwargs: session)
    monkeypatch.setattr("distrobridge.fedora._session_metadata", lambda *args: metadata)
    monkeypatch.setattr(
        "distrobridge.fedora._validate_forwarded_session",
        lambda *args: (_ for _ in ()).throw(RuntimeError("socket inode mismatch")),
    )
    with pytest.raises(RuntimeError, match="socket inode mismatch"):
        create_fedora_environment(
            ENGINE, "fedora-broken-session", approved=True, wayland=True,
        )
    assert calls[-1][:3] == ("rm", "--force", environment_container_name("fedora-broken-session"))


def test_fedora_pipewire_only_mounts_only_pipewire_socket(tmp_path, monkeypatch):
    runtime = tmp_path / "runtime"
    pipewire_socket = runtime / "pipewire-0"
    session = HostSession(1000, 1000, runtime, None, None, pipewire_socket)
    calls = []

    def fake_container(engine, *args, timeout=60):
        calls.append(args)
        return subprocess.CompletedProcess(args, 0, "", "")

    metadata = {
        "wayland": "false",
        "pipewire": "true",
        "uid": "1000",
        "gid": "1000",
        "runtime_dir": str(runtime),
        "wayland_display": "",
    }
    monkeypatch.setattr("distrobridge.fedora._inspect", lambda *args: None)
    monkeypatch.setattr("distrobridge.fedora._assert_fedora", lambda *args: None)
    monkeypatch.setattr("distrobridge.fedora._container", fake_container)
    monkeypatch.setattr("distrobridge.fedora.discover_host_session", lambda **kwargs: session)
    monkeypatch.setattr("distrobridge.fedora._session_metadata", lambda *args: metadata)
    monkeypatch.setattr(
        "distrobridge.fedora._validate_forwarded_session",
        lambda *args: (65534, 65534, "/run/user/65534", []),
    )
    create_fedora_environment(
        ENGINE, "fedora-pipewire-only", approved=True, pipewire=True,
    )
    command = calls[0]
    mounts = [
        command[index + 1]
        for index, value in enumerate(command[:-1])
        if value == "--mount"
    ]
    assert mounts == [
        f"type=glob,src={pipewire_socket},destination=/run/user/65534",
    ]
