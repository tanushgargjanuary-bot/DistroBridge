from __future__ import annotations

import os
import socket
import uuid

import pytest

from distrobridge.containers import (
    _container,
    create_environment,
    detect_container_engine,
    remove_environment,
    run_application,
)


@pytest.mark.skipif(
    os.environ.get("DISTROBRIDGE_REAL_CONTAINER_TESTS") != "1",
    reason="Set DISTROBRIDGE_REAL_CONTAINER_TESTS=1 to run real rootless container tests",
)
def test_real_rootless_debian_environment_lifecycle():
    engine = detect_container_engine()
    if engine is None:
        pytest.fail(
            "Real-container testing was explicitly requested, but no supported rootless "
            "Podman or Docker engine is available."
        )
    assert engine.rootless is True
    name = f"phase9-smoke-{uuid.uuid4().hex[:10]}"
    environment = create_environment(engine, name, approved=True, network="none")
    try:
        result = _container(
            engine, "exec", environment.container_name, "cat", "/etc/os-release",
            timeout=20,
        )
        assert result.returncode == 0
        assert "ID=debian" in result.stdout
        uid = _container(
            engine, "exec", "--user", "65534:65534", environment.container_name,
            "id", "-u", timeout=20,
        )
        assert uid.returncode == 0
        assert uid.stdout.strip() == "65534"
    finally:
        remove_environment(engine, name, approved=True)


@pytest.mark.skipif(
    os.environ.get("DISTROBRIDGE_REAL_CONTAINER_TESTS") != "1",
    reason="Set DISTROBRIDGE_REAL_CONTAINER_TESTS=1 to run real rootless container tests",
)
def test_real_rootless_wayland_pipewire_socket_mounts(tmp_path, monkeypatch):
    engine = detect_container_engine()
    if engine is None:
        pytest.fail("Real session socket testing was requested, but no rootless engine is available")
    if engine.kind != "podman":
        pytest.skip("Wayland/PipeWire socket mounts currently require rootless Podman")
    runtime = tmp_path / "xdg-runtime"
    runtime.mkdir()
    runtime.chmod(0o700)
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(runtime))
    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-0")
    wayland = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    pipewire = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    wayland.bind(str(runtime / "wayland-0"))
    pipewire.bind(str(runtime / "pipewire-0"))
    name = f"phase10-session-{uuid.uuid4().hex[:10]}"
    environment = None
    try:
        environment = create_environment(
            engine, name, approved=True, wayland=True, pipewire=True, network="none",
        )
        assert environment.wayland is True
        assert environment.pipewire is True
        runtime_owner = _container(
            engine, "exec", environment.container_name, "stat", "-c", "%u:%g",
            "/run/user/65534", timeout=20,
        )
        assert runtime_owner.returncode == 0
        assert runtime_owner.stdout.strip() == "65534:65534"
        for socket_name in ("wayland-0", "pipewire-0"):
            mounted = _container(
                engine, "exec", environment.container_name, "stat", "-c", "%u:%g",
                f"/run/user/65534/{socket_name}", timeout=20,
            )
            assert mounted.returncode == 0
            assert mounted.stdout.strip() == "65534:65534"
        uid = _container(
            engine, "exec", "--user", "65534:65534", environment.container_name,
            "id", "-u", timeout=20,
        )
        assert uid.returncode == 0
        assert uid.stdout.strip() == "65534"
    finally:
        if environment is not None:
            remove_environment(engine, name, approved=True)
        wayland.close()
        pipewire.close()



@pytest.mark.skipif(
    os.environ.get("DISTROBRIDGE_REAL_DESKTOP_TESTS") != "1",
    reason="Set DISTROBRIDGE_REAL_DESKTOP_TESTS=1 to test real Wayland and PipeWire servers",
)
def test_real_wayland_and_pipewire_protocol_connections():
    engine = detect_container_engine()
    if engine is None or engine.kind != "podman":
        pytest.fail("Real desktop testing requires rootless Podman")
    name = f"phase11-desktop-{uuid.uuid4().hex[:10]}"
    environment = None
    try:
        environment = create_environment(
            engine, name, approved=True, wayland=True, pipewire=True, network="bridge",
        )
        assert environment.wayland is True
        assert environment.pipewire is True

        updated = _container(
            engine, "exec", environment.container_name,
            "apt-get", "update", "-o", "Acquire::Retries=0",
            "-o", "Acquire::http::Timeout=30", timeout=300,
        )
        if updated.returncode != 0:
            pytest.fail(f"Container apt-get update failed:\\n{updated.stdout}\\n{updated.stderr}")

        installed = _container(
            engine, "exec", environment.container_name, "env",
            "DEBIAN_FRONTEND=noninteractive", "apt-get", "install", "--yes",
            "--no-install-recommends", "wayland-utils", "pipewire-bin", timeout=300,
        )
        if installed.returncode != 0:
            pytest.fail(f"Installing Wayland/PipeWire clients failed:\\n{installed.stdout}\\n{installed.stderr}")

        wayland_status = run_application(
            engine, environment.container_name, "/usr/bin/wayland-info",
        )
        assert wayland_status == 0, "wayland-info could not connect to the host compositor"

        pipewire_status = run_application(
            engine, environment.container_name, "/usr/bin/pw-cli", ["info", "0"],
        )
        assert pipewire_status == 0, "pw-cli could not connect to the host PipeWire server"
    finally:
        if environment is not None:
            remove_environment(engine, name, approved=True)
