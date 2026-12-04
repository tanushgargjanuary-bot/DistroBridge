"""Read-only host capability checks."""

from __future__ import annotations

import shutil
from dataclasses import dataclass

from distrobridge.system import host_info


@dataclass(frozen=True)
class Check:
    name: str
    available: bool
    detail: str


def run_checks() -> list[Check]:
    """Check host prerequisites without installing or changing anything."""
    checks: list[Check] = []
    info = host_info()
    checks.append(Check("Linux host", "linux" in info["kernel"].lower() or bool(info["id"]), info["distribution"]))

    for command, purpose in (
        ("pacman", "Arch package manager"),
        ("apt-get", "Debian package manager"),
        ("podman", "Podman container runtime"),
        ("docker", "Docker container runtime"),
        ("distrobox", "Distrobox compatibility manager"),
        ("java", "Java runtime"),
    ):
        path = shutil.which(command)
        checks.append(Check(command, path is not None, path or f"Not found ({purpose})"))

    return checks
