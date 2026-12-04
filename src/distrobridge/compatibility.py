"""Compatibility analysis for Debian packages before any host/container mutation."""
from __future__ import annotations

import platform
from dataclasses import asdict, dataclass

from distrobridge.debian import DebianPackage

_ARCH_ALIASES = {
    "x86_64": {"amd64", "x86_64"},
    "amd64": {"amd64", "x86_64"},
    "aarch64": {"arm64", "aarch64"},
    "arm64": {"arm64", "aarch64"},
    "i386": {"i386", "i486", "i586", "i686", "x86"},
    "i686": {"i386", "i486", "i586", "i686", "x86"},
}


@dataclass(frozen=True)
class CompatibilityReport:
    package: str
    package_architecture: str
    host_architecture: str
    architecture_compatible: bool
    native_execution_recommended: bool
    container_fallback_recommended: bool
    reasons: tuple[str, ...]
    limitations: tuple[str, ...]


def analyze_debian_package(
    package: DebianPackage, host_architecture: str | None = None
) -> CompatibilityReport:
    host = (host_architecture or platform.machine()).lower()
    compatible = (
        package.architecture.lower() == "all"
        or package.architecture.lower() in _ARCH_ALIASES.get(host, {host})
    )
    if compatible:
        reasons = ("Package architecture matches the host.",)
    else:
        reasons = (
            f"Package architecture {package.architecture} does not match host architecture {host}.",
        )

    limitations = (
        "A Debian userspace provides Debian libraries and package dependencies, not a different host kernel.",
        "Kernel modules, host drivers, privileged services, and hardware-specific integration are not made portable by a container.",
        "GUI applications require explicit display and audio integration; this phase does not automatically expose host sockets.",
        "Dependency expressions are parsed, but final satisfiability is delegated to APT inside the Debian environment.",
    )
    return CompatibilityReport(
        package=package.package,
        package_architecture=package.architecture,
        host_architecture=host,
        architecture_compatible=compatible,
        native_execution_recommended=False,
        container_fallback_recommended=compatible,
        reasons=reasons,
        limitations=limitations,
    )


def report_dict(report: CompatibilityReport) -> dict[str, object]:
    return asdict(report)
