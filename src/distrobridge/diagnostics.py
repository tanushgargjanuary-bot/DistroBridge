"""Read-only host capability checks."""
from __future__ import annotations

import shutil
from dataclasses import dataclass

from distrobridge.containers import detect_container_engine
from distrobridge.system import host_info


@dataclass(frozen=True)
class Check:
    name: str
    available: bool
    detail: str


def run_checks() -> list[Check]:
    checks: list[Check] = []
    info = host_info()
    checks.append(
        Check(
            "Linux host",
            "linux" in info["kernel"].lower() or bool(info["id"]),
            info["distribution"],
        )
    )

    commands = (
        ("pacman", "Arch package manager"),
        ("apt-get", "Debian package manager"),
        ("podman", "Podman container runtime"),
        ("docker", "Docker container runtime"),
        ("distrobox", "Distrobox compatibility manager"),
        ("java", "Java runtime"),
        ("readelf", "ELF inspection utility"),
    )
    for command, purpose in commands:
        path = shutil.which(command)
        checks.append(
            Check(command, path is not None, path or f"Not found ({purpose})")
        )

    engine = detect_container_engine()
    detail = f"{engine.kind} {engine.version}" if engine else "No supported rootless Podman or Docker engine"
    checks.append(Check("Rootless container engine", engine is not None, detail))
    return checks
