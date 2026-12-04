"""Backend selection shared by native execution and Debian package workflows."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from distrobridge.detection import detect_file


@dataclass(frozen=True)
class BackendSelection:
    backend: str
    reason: str
    requires_installation: bool


def select_backend(path: str | Path) -> BackendSelection:
    detection = detect_file(path)
    if detection.format == "rpm":
        return BackendSelection(
            "fedora-container",
            "An RPM package must be installed inside an isolated Fedora userspace.",
            True,
        )
    if detection.format == "deb":
        return BackendSelection(
            "debian-container",
            "A Debian package must be installed in an isolated Debian userspace before its application can run.",
            True,
        )
    if detection.format in {"jar", "elf", "appimage"}:
        return BackendSelection(
            "native",
            "A native execution handler is available for this artifact type.",
            False,
        )
    return BackendSelection(
        "unsupported",
        f"No execution backend is available for {detection.format}.",
        False,
    )
