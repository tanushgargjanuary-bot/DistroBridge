from __future__ import annotations

import os
import socket
import stat
import uuid
from pathlib import Path

import pytest

from distrobridge.containers import detect_container_engine
from distrobridge.fedora import (
    create_fedora_environment,
    remove_fedora_environment,
    run_fedora_application,
)


@pytest.mark.skipif(
    os.environ.get("DISTROBRIDGE_REAL_FEDORA_SESSION_TESTS") != "1",
    reason="Set DISTROBRIDGE_REAL_FEDORA_SESSION_TESTS=1 to test Fedora socket forwarding",
)
def test_real_rootless_fedora_mounts_only_requested_wayland_pipewire_sockets(monkeypatch):
    engine = detect_container_engine()
    if engine is None or engine.kind != "podman":
        pytest.fail("Fedora session tests require rootless Podman")

    raw_runtime = os.environ.get("XDG_RUNTIME_DIR")
    if not raw_runtime:
        pytest.fail("XDG_RUNTIME_DIR is required for the real Fedora session test")
    runtime = Path(raw_runtime)
    if stat.S_IMODE(runtime.stat().st_mode) != 0o700:
        pytest.fail("XDG_RUNTIME_DIR must have mode 0700")

    created_sockets: list[tuple[socket.socket, Path]] = []
    display = os.environ.get("WAYLAND_DISPLAY", "")
    wayland_path = runtime / display if display else None
    if wayland_path is None or not wayland_path.exists():
        display = f"distrobridge-wayland-{uuid.uuid4().hex[:8]}"
        wayland_path = runtime / display
        wayland_socket = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        wayland_socket.bind(str(wayland_path))
        created_sockets.append((wayland_socket, wayland_path))
        monkeypatch.setenv("WAYLAND_DISPLAY", display)

    pipewire_path = runtime / "pipewire-0"
    if pipewire_path.exists():
        if not stat.S_ISSOCK(pipewire_path.stat().st_mode):
            pytest.fail("pipewire-0 exists but is not a Unix socket")
    else:
        pipewire_socket = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        pipewire_socket.bind(str(pipewire_path))
        created_sockets.append((pipewire_socket, pipewire_path))

    name = f"fedora-session-{uuid.uuid4().hex[:10]}"
    environment = None
    try:
        environment = create_fedora_environment(
            engine, name, approved=True, wayland=True, pipewire=True,
        )
        assert environment.wayland is True
        assert environment.pipewire is True
        script = (
            'test "$XDG_RUNTIME_DIR" = "/run/user/65534" && '
            f'test "$WAYLAND_DISPLAY" = "{display}" && '
            'test "$PIPEWIRE_REMOTE" = "pipewire-0" && '
            'test -S "$XDG_RUNTIME_DIR/$WAYLAND_DISPLAY" && '
            'test -S "$XDG_RUNTIME_DIR/pipewire-0"'
        )
        assert run_fedora_application(
            engine, environment.container_name, "/usr/bin/env",
            ["sh", "-c", script],
        ) == 0
    finally:
        if environment is not None:
            remove_fedora_environment(engine, name, approved=True)
        for handle, path in created_sockets:
            handle.close()
            path.unlink(missing_ok=True)
