"""Explicit read-only acceptance checks for real Arch/Omarchy hosts."""

from __future__ import annotations

import os
import shutil

from distrobridge.dependency_resolution import collect_host_inventory
from distrobridge.system import read_os_release


def test_arch_host_identity_and_live_pacman_inventory():
    if os.environ.get("DISTROBRIDGE_ARCH_HOST_TESTS") != "1":
        import pytest

        pytest.skip("run scripts/acceptance.sh --arch-host on an Arch-family host")

    release = read_os_release()
    distro = release.get("ID", "").lower()
    assert distro in {"arch", "omarchy", "manjaro", "endeavouros"}
    assert shutil.which("pacman"), "pacman is required for Arch host inventory"

    inventory = collect_host_inventory(os_release=release)
    assert inventory.package_manager == "pacman"
    assert inventory.inventory_complete, "; ".join(inventory.warnings)
    installed = dict(inventory.installed_packages)
    assert "glibc" in installed
    assert "pacman" in installed
