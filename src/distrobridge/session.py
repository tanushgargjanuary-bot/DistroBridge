"""Least-privilege discovery and validation of host GUI/audio sockets."""
from __future__ import annotations

import os
import re
import stat
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class HostSession:
    uid: int
    gid: int
    runtime_dir: Path
    wayland_display: str | None = None
    wayland_socket: Path | None = None
    pipewire_socket: Path | None = None


def _socket_path(runtime_dir: Path, name: str, uid: int) -> Path:
    path = runtime_dir / name
    if any(char in str(path) for char in ":,*?[]"):
        raise ValueError("Session socket path contains unsupported mount/glob characters")
    if path.is_symlink():
        raise ValueError(f"Refusing to forward a symbolic-link session socket: {path}")
    try:
        info = path.stat(follow_symlinks=False)
    except OSError as exc:
        raise ValueError(f"Required session socket is unavailable: {path}: {exc}") from exc
    if not stat.S_ISSOCK(info.st_mode):
        raise ValueError(f"Session path is not a Unix socket: {path}")
    if info.st_uid != uid:
        raise PermissionError(f"Session socket is not owned by the current user: {path}")
    if info.st_mode & stat.S_IWOTH:
        raise PermissionError(f"Session socket is world-writable: {path}")
    return path


def discover_host_session(*, wayland: bool, pipewire: bool) -> HostSession:
    """Validate only requested sockets; never expose the runtime directory itself."""
    if not wayland and not pipewire:
        raise ValueError("At least one session capability must be requested")
    uid = os.getuid()
    gid = os.getgid()
    raw_runtime = os.environ.get("XDG_RUNTIME_DIR")
    if not raw_runtime:
        raise ValueError("XDG_RUNTIME_DIR is not set; cannot safely forward desktop sockets")
    runtime_dir = Path(raw_runtime)
    if not runtime_dir.is_absolute() or runtime_dir.is_symlink():
        raise ValueError("XDG_RUNTIME_DIR must be an absolute, non-symlink directory")
    try:
        resolved = runtime_dir.resolve(strict=True)
        info = resolved.stat()
    except OSError as exc:
        raise ValueError(f"XDG_RUNTIME_DIR is unavailable: {exc}") from exc
    if resolved != runtime_dir:
        raise ValueError("XDG_RUNTIME_DIR must not contain symbolic-link path components")
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != uid:
        raise PermissionError("XDG_RUNTIME_DIR must be a directory owned by the current user")
    if stat.S_IMODE(info.st_mode) != 0o700:
        raise PermissionError("XDG_RUNTIME_DIR must have mode 0700")

    display = None
    wayland_socket = None
    pipewire_socket = None
    if wayland:
        display = os.environ.get("WAYLAND_DISPLAY", "wayland-0")
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", display):
            raise ValueError("WAYLAND_DISPLAY must be a socket basename, not an arbitrary path")
        wayland_socket = _socket_path(runtime_dir, display, uid)
    if pipewire:
        pipewire_socket = _socket_path(runtime_dir, "pipewire-0", uid)
    return HostSession(uid, gid, runtime_dir, display, wayland_socket, pipewire_socket)
