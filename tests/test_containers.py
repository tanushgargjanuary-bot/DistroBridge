from __future__ import annotations

import subprocess

import pytest

from distrobridge.containers import (
    ContainerEngine,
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


def test_run_application_rejects_unsafe_working_directory():
    engine = ContainerEngine("/usr/bin/podman", "podman", "5.0", True)
    with pytest.raises(ValueError):
        run_application(
            engine, "distrobridge-test", "/usr/bin/demo",
            working_directory="/home/../etc",
        )


def test_interactive_container_application_uses_host_tty(monkeypatch):
    captured = {}

    def fake_container(engine, *args, timeout=60):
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
            return subprocess.CompletedProcess(command, 1, "", "not found")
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
        assert "--userns=keep-id" in command
        assert "--tmpfs" in command
        assert str(runtime / "wayland-0") + f":/run/user/{os.getuid()}/wayland-0:rw" in command
        assert str(runtime / "pipewire-0") + f":/run/user/{os.getuid()}/pipewire-0:rw" in command
        volumes = [
            command[index + 1]
            for index, value in enumerate(command[:-1])
            if value == "--volume"
        ]
        assert len(volumes) == 2
        assert str(runtime) not in volumes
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
