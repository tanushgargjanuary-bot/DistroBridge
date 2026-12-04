"""Linux host identification helpers."""

from __future__ import annotations

import platform
from pathlib import Path


def read_os_release(path: Path = Path("/etc/os-release")) -> dict[str, str]:
    """Parse os-release key/value data without executing or sourcing the file."""
    data: dict[str, str] = {}
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return data

    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        data[key] = value.strip().strip('"').strip("'")
    return data


def host_info() -> dict[str, str]:
    """Return basic host details suitable for diagnostics."""
    release = read_os_release()
    return {
        "distribution": release.get("PRETTY_NAME", release.get("NAME", "Unknown Linux")),
        "id": release.get("ID", "unknown"),
        "version": release.get("VERSION_ID", "unknown"),
        "kernel": platform.release(),
        "architecture": platform.machine(),
        "python": platform.python_version(),
    }
