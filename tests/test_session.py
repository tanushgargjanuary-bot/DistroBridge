from __future__ import annotations

import os
import socket

import pytest

from distrobridge.session import discover_host_session


def _runtime(tmp_path, monkeypatch):
    runtime = tmp_path / "runtime"
    runtime.mkdir()
    runtime.chmod(0o700)
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(runtime))
    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-0")
    return runtime


def _socket(path):
    handle = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    handle.bind(str(path))
    return handle


def test_discovers_only_requested_wayland_and_pipewire_sockets(tmp_path, monkeypatch):
    runtime = _runtime(tmp_path, monkeypatch)
    wayland = _socket(runtime / "wayland-0")
    pipewire = _socket(runtime / "pipewire-0")
    try:
        session = discover_host_session(wayland=True, pipewire=True)
        assert session.uid == os.getuid()
        assert session.gid == os.getgid()
        assert session.runtime_dir == runtime
        assert session.wayland_socket == runtime / "wayland-0"
        assert session.pipewire_socket == runtime / "pipewire-0"
    finally:
        wayland.close()
        pipewire.close()


def test_rejects_missing_requested_socket(tmp_path, monkeypatch):
    _runtime(tmp_path, monkeypatch)
    with pytest.raises(ValueError, match="unavailable"):
        discover_host_session(wayland=True, pipewire=False)


def test_rejects_symlinked_runtime_directory(tmp_path, monkeypatch):
    runtime = _runtime(tmp_path, monkeypatch)
    link = tmp_path / "runtime-link"
    link.symlink_to(runtime, target_is_directory=True)
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(link))
    with pytest.raises(ValueError, match="non-symlink"):
        discover_host_session(wayland=True, pipewire=False)


def test_rejects_runtime_directory_with_unsafe_permissions(tmp_path, monkeypatch):
    runtime = _runtime(tmp_path, monkeypatch)
    runtime.chmod(0o755)
    with pytest.raises(PermissionError, match="mode 0700"):
        discover_host_session(wayland=False, pipewire=True)


def test_rejects_non_socket_and_wrong_display_name(tmp_path, monkeypatch):
    runtime = _runtime(tmp_path, monkeypatch)
    (runtime / "wayland-0").write_text("not a socket")
    with pytest.raises(ValueError, match="not a Unix socket"):
        discover_host_session(wayland=True, pipewire=False)
    monkeypatch.setenv("WAYLAND_DISPLAY", "../outside")
    with pytest.raises(ValueError, match="socket basename"):
        discover_host_session(wayland=True, pipewire=False)


def test_rejects_socket_owned_by_another_uid(tmp_path, monkeypatch):
    runtime = _runtime(tmp_path, monkeypatch)
    handle = _socket(runtime / "pipewire-0")
    from pathlib import Path
    from types import SimpleNamespace

    actual_uid = os.getuid()
    original_stat = Path.stat

    def fake_stat(path, *args, **kwargs):
        info = original_stat(path, *args, **kwargs)
        if path == runtime / "pipewire-0":
            return SimpleNamespace(st_mode=info.st_mode, st_uid=actual_uid + 1)
        return info

    monkeypatch.setattr(Path, "stat", fake_stat)
    try:
        with pytest.raises(PermissionError, match="not owned"):
            discover_host_session(wayland=False, pipewire=True)
    finally:
        handle.close()
