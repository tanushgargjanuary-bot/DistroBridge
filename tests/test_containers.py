from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from distrobridge.containers import (
    ContainerEngine,
    _validate_forwarded_session,
    create_environment,
    environment_container_name,
    install_deb,
    run_application,
)


def test_environment_name_is_stable_and_safe():
    name = environment_container_name("Debian Stable")
    assert name == environment_container_name("Debian Stable")
    assert name.startswith("distrobridge-debian-stable-")


def test_create_environment_uses_restricted_rootless_options(monkeypatch):
    calls = []

    def fake_run(command, timeout=30):
        calls.append(command)
        if "inspect" in command:
            return subprocess.CompletedProcess(command, 1, "", "not found")
        if "exec" in command:
            return subprocess.CompletedProcess(command, 0, "ID=debian\n", "")
        return subprocess.CompletedProcess(command, 0, "container-id", "")

    monkeypatch.setattr("distrobridge.containers._run", fake_run)
    engine = ContainerEngine("/usr/bin/podman", "podman", "5.0", True)
    environment = create_environment(engine, "debian-stable", approved=True)
    create_command = next(command for command in calls if "run" in command)
    assert environment.running
    assert "--cap-drop=ALL" in create_command
    assert "--cap-add=CHOWN,DAC_OVERRIDE,FOWNER,FSETID,SETGID,SETUID" in create_command
    assert "--security-opt=no-new-privileges" in create_command
    assert "--network=bridge" in create_command
    assert "--memory-swap=2g" in create_command
    assert "--cpus=2" in create_command
    assert "--init" in create_command
    assert "--ipc=private" in create_command
    assert "--uts=private" in create_command
    assert "--userns=keep-id" in create_command
    assert not any("privileged" in item for item in create_command)


def test_run_application_rejects_untrusted_path():
    engine = ContainerEngine("/usr/bin/podman", "podman", "5.0", True)
    with pytest.raises(ValueError):
        run_application(engine, "distrobridge-test", "/etc/passwd")


def test_run_application_verifies_debian_and_streams_arguments(monkeypatch):
    calls = []
    captured = {}

    def fake_container(engine, *args, timeout=60):
        calls.append((args, timeout))
        if args[0] == "inspect":
            return subprocess.CompletedProcess(args, 0, "debian", "")
        return subprocess.CompletedProcess(args, 0, "ID=debian\n", "")

    def fake_run(command, **kwargs):
        captured["command"] = command
        captured["kwargs"] = kwargs
        return subprocess.CompletedProcess(command, 9)

    monkeypatch.setattr("distrobridge.containers._container", fake_container)
    monkeypatch.setattr("distrobridge.containers.subprocess.run", fake_run)
    engine = ContainerEngine("/usr/bin/podman", "podman", "5.0", True)
    assert run_application(
        engine, "distrobridge-test", "/usr/bin/demo", ["two words", "--flag"],
        working_directory="/home/demo",
    ) == 9
    assert captured["command"] == [
        "/usr/bin/podman", "exec", "--user", "65534:65534",
        "--workdir", "/home/demo", "distrobridge-test", "env",
        "HOME=/tmp", "/usr/bin/demo", "two words", "--flag",
    ]
    assert captured["kwargs"] == {"check": False, "timeout": 3600}


def test_run_application_rejects_unsafe_working_directory_before_engine_calls(monkeypatch):
    engine = ContainerEngine("/usr/bin/podman", "podman", "5.0", True)

    def unexpected_engine_call(*args, **kwargs):
        pytest.fail("invalid working directory must be rejected before container inspection")

    monkeypatch.setattr("distrobridge.containers.subprocess.run", unexpected_engine_call)
    with pytest.raises(ValueError, match="safe absolute path"):
        run_application(
            engine, "distrobridge-test", "/usr/bin/demo",
            working_directory="/home/../etc",
        )


def test_interactive_container_application_uses_host_tty(monkeypatch):
    captured = {}

    def fake_container(engine, *args, timeout=60):
        if args[0] == "inspect":
            return subprocess.CompletedProcess(args, 0, "debian", "")
        return subprocess.CompletedProcess(args, 0, "ID=debian\n", "")

    def fake_run(command, **kwargs):
        captured["command"] = command
        captured["kwargs"] = kwargs
        return subprocess.CompletedProcess(command, 6)

    monkeypatch.setattr("distrobridge.containers._container", fake_container)
    monkeypatch.setattr("distrobridge.containers.subprocess.run", fake_run)
    engine = ContainerEngine("/usr/bin/podman", "podman", "5.0", True)
    assert run_application(
        engine, "distrobridge-test", "/usr/bin/demo", interactive=True
    ) == 6
    assert "--interactive" in captured["command"]
    assert "--tty" in captured["command"]
    assert captured["kwargs"]["timeout"] == 3600
    assert "capture_output" not in captured["kwargs"]



def test_rootful_engine_is_rejected_before_any_container_operation(monkeypatch):
    called = False

    def fake_run(command, timeout=30):
        nonlocal called
        called = True
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr("distrobridge.containers._run", fake_run)
    engine = ContainerEngine("/usr/bin/docker", "docker", "27.0", False)
    with pytest.raises(PermissionError, match="rootful"):
        create_environment(engine, "unsafe", approved=True)
    assert called is False



def test_failed_package_install_reports_partial_state_and_cleans_uploaded_deb(tmp_path, monkeypatch):
    package = tmp_path / "sample.deb"
    package.write_bytes(b"deb")
    calls = []

    def fake_container(engine, *args, timeout=60):
        calls.append(args)
        if args[:3] == ("exec", "distrobridge-test", "cat"):
            return subprocess.CompletedProcess(args, 0, "ID=debian\n", "")
        if args[:3] == ("exec", "distrobridge-test", "apt-get") and args[3] == "update":
            return subprocess.CompletedProcess(args, 0, "", "")
        if args[:3] == ("exec", "distrobridge-test", "apt-get") and args[3] == "install":
            return subprocess.CompletedProcess(args, 1, "", "dpkg interrupted")
        return subprocess.CompletedProcess(args, 0, "", "")

    monkeypatch.setattr("distrobridge.containers._container", fake_container)
    engine = ContainerEngine("/usr/bin/podman", "podman", "5.0", True)
    with pytest.raises(RuntimeError, match="partial package-manager changes"):
        install_deb(engine, "distrobridge-test", package, approved=True)
    assert any(
        args[:5] == ("exec", "distrobridge-test", "rm", "-f", "/tmp/distrobridge-package.deb")
        for args in calls
    )



def test_rootful_engine_cannot_launch_application(monkeypatch):
    invoked = False

    def fake_run(command, **kwargs):
        nonlocal invoked
        invoked = True
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr("distrobridge.containers.subprocess.run", fake_run)
    engine = ContainerEngine("/usr/bin/docker", "docker", "27.0", False)
    with pytest.raises(PermissionError, match="rootful"):
        run_application(engine, "distrobridge-demo", "/usr/bin/demo")
    assert invoked is False


def test_create_environment_can_opt_in_to_individual_wayland_and_pipewire_sockets(tmp_path, monkeypatch):
    import os
    import socket

    runtime = tmp_path / "runtime"
    runtime.mkdir()
    runtime.chmod(0o700)
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(runtime))
    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-0")
    wayland = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    pipewire = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    wayland.bind(str(runtime / "wayland-0"))
    pipewire.bind(str(runtime / "pipewire-0"))
    calls = []

    def fake_run(command, timeout=30):
        calls.append(command)
        if "inspect" in command:
            template = command[3]
            labels = {
                "wayland": "true",
                "pipewire": "true",
                "uid": str(os.getuid()),
                "gid": str(os.getgid()),
                "runtime_dir": str(runtime),
                "wayland_display": "wayland-0",
            }
            for key, value in sorted(labels.items(), key=lambda item: -len(item[0])):
                if f"io.distrobridge.session.{key}" in template:
                    return subprocess.CompletedProcess(command, 0, value, "")
            return subprocess.CompletedProcess(command, 1, "", "not found")
        if "stat" in command:
            socket_path = runtime / Path(command[-1]).name
            return subprocess.CompletedProcess(command, 0, str(socket_path.stat().st_ino), "")
        if "exec" in command:
            return subprocess.CompletedProcess(command, 0, "ID=debian\n", "")
        return subprocess.CompletedProcess(command, 0, "container-id", "")

    monkeypatch.setattr("distrobridge.containers._run", fake_run)
    engine = ContainerEngine("/usr/bin/podman", "podman", "5.0", True)
    try:
        environment = create_environment(
            engine, "desktop", approved=True, wayland=True, pipewire=True,
        )
        command = next(item for item in calls if "run" in item)
        assert environment.wayland is True
        assert environment.pipewire is True
        assert "--userns=keep-id:uid=65534,gid=65534" in command
        assert "--tmpfs" in command
        assert any("chown" in call for call in calls)
        mounts = [
            command[index + 1]
            for index, value in enumerate(command[:-1])
            if value == "--mount"
        ]
        assert mounts == [
            f"type=glob,src={runtime / 'wayland-0'},destination=/run/user/65534",
            f"type=glob,src={runtime / 'pipewire-0'},destination=/run/user/65534",
        ]
        assert all(str(runtime) not in value or value.startswith("type=glob,src=") for value in mounts)
        assert "io.distrobridge.session.wayland=true" in command
        assert "io.distrobridge.session.pipewire=true" in command
    finally:
        wayland.close()
        pipewire.close()


def test_session_forwarding_rejects_rootless_docker(tmp_path, monkeypatch):
    runtime = tmp_path / "runtime"
    runtime.mkdir()
    runtime.chmod(0o700)
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(runtime))
    called = False

    def fake_run(command, timeout=30):
        nonlocal called
        called = True
        return subprocess.CompletedProcess(command, 1, "", "")

    monkeypatch.setattr("distrobridge.containers._run", fake_run)
    engine = ContainerEngine("/usr/bin/docker", "docker", "27.0", True)
    with pytest.raises(PermissionError, match="rootless Podman"):
        create_environment(engine, "desktop", approved=True, wayland=True)
    assert called is False


def test_forwarded_session_validates_owner_and_mounted_socket_inode(tmp_path, monkeypatch):
    import os
    import socket

    from distrobridge.session import HostSession

    socket_path = tmp_path / "wayland-0"
    handle = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    handle.bind(str(socket_path))
    session = HostSession(
        os.getuid(), os.getgid(), tmp_path, "wayland-0", socket_path, None,
    )
    monkeypatch.setattr("distrobridge.containers.discover_host_session", lambda **kwargs: session)
    engine = ContainerEngine("/usr/bin/podman", "podman", "5.0", True)
    metadata = {
        "wayland": "true",
        "pipewire": "false",
        "uid": str(os.getuid()),
        "gid": str(os.getgid()),
        "runtime_dir": str(tmp_path),
        "wayland_display": "wayland-0",
    }

    def matching_socket(engine_arg, *args, timeout=60):
        return subprocess.CompletedProcess(args, 0, str(socket_path.stat().st_ino), "")

    monkeypatch.setattr("distrobridge.containers._container", matching_socket)
    try:
        uid, gid, runtime_target, mounts = _validate_forwarded_session(
            engine, "distrobridge-test", metadata,
        )
        assert (uid, gid) == (65534, 65534)
        assert runtime_target == "/run/user/65534"
        assert mounts == [(socket_path, f"{runtime_target}/wayland-0")]
    finally:
        handle.close()


def test_forwarded_session_fails_closed_for_stale_socket(tmp_path, monkeypatch):
    import os
    import socket

    from distrobridge.session import HostSession

    socket_path = tmp_path / "wayland-0"
    handle = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    handle.bind(str(socket_path))
    session = HostSession(
        os.getuid(), os.getgid(), tmp_path, "wayland-0", socket_path, None,
    )
    monkeypatch.setattr("distrobridge.containers.discover_host_session", lambda **kwargs: session)
    monkeypatch.setattr(
        "distrobridge.containers._container",
        lambda engine_arg, *args, timeout=60: subprocess.CompletedProcess(args, 0, "0", ""),
    )
    engine = ContainerEngine("/usr/bin/podman", "podman", "5.0", True)
    metadata = {
        "wayland": "true", "pipewire": "false",
        "uid": str(os.getuid()), "gid": str(os.getgid()),
        "runtime_dir": str(tmp_path), "wayland_display": "wayland-0",
    }
    try:
        with pytest.raises(RuntimeError, match="stale or unavailable"):
            _validate_forwarded_session(engine, "distrobridge-test", metadata)
    finally:
        handle.close()


def test_run_application_uses_mapped_uid_and_only_enabled_session_variables(monkeypatch):
    captured = {}
    uid = 1234
    metadata = {
        "wayland": "true",
        "pipewire": "true",
        "uid": str(uid),
        "gid": "1234",
        "runtime_dir": "/run/user/1234",
        "wayland_display": "wayland-0",
    }
    monkeypatch.setattr("distrobridge.containers._session_metadata", lambda *args: metadata)
    monkeypatch.setattr(
        "distrobridge.containers._validate_forwarded_session",
        lambda *args: (65534, 65534, "/run/user/65534", []),
    )
    monkeypatch.setattr("distrobridge.containers._assert_debian", lambda *args: None)

    def fake_run(command, **kwargs):
        captured["command"] = command
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr("distrobridge.containers.subprocess.run", fake_run)
    engine = ContainerEngine("/usr/bin/podman", "podman", "5.0", True)
    assert run_application(engine, "distrobridge-desktop", "/usr/bin/demo") == 0
    command = captured["command"]
    assert command[command.index("--user") + 1] == "65534:65534"
    assert "XDG_RUNTIME_DIR=/run/user/65534" in command
    assert "WAYLAND_DISPLAY=wayland-0" in command
    assert "PIPEWIRE_REMOTE=pipewire-0" in command


def test_environment_create_cli_parses_explicit_session_flags():
    from distrobridge.cli import _parser

    args = _parser().parse_args([
        "environment", "create", "desktop", "--wayland", "--pipewire",
    ])
    assert args.wayland is True
    assert args.pipewire is True



def test_create_environment_rejects_unsupported_network_modes():
    engine = ContainerEngine("/usr/bin/podman", "podman", "5.0", True)
    with pytest.raises(ValueError, match="bridge or none"):
        create_environment(engine, "bad-network", approved=True, network="host")


def test_debian_environment_removal_refuses_fedora_label(monkeypatch):
    from distrobridge.containers import remove_environment

    monkeypatch.setattr("distrobridge.containers._inspect", lambda *args: "fedora")
    with pytest.raises(RuntimeError, match="fedora remove"):
        remove_environment(
            ContainerEngine("/usr/bin/podman", "podman", "5.0", True),
            "fedora-test", approved=True,
        )
