"""Live Arch userspace checks; enabled only in the dedicated Arch CI job."""

from __future__ import annotations

import shutil

import pytest

from distrobridge.dependency_resolution import collect_host_inventory
from distrobridge.system import read_os_release


pytestmark = pytest.mark.skipif(
    __import__("os").environ.get("DISTROBRIDGE_ARCH_CONTAINER_TESTS") != "1",
    reason="requires the dedicated Arch Linux userspace CI job",
)


def test_arch_os_release_and_pacman_inventory_are_live_and_read_only():
    release = read_os_release()
    assert release.get("ID", "").lower() == "arch"
    assert shutil.which("pacman")

    inventory = collect_host_inventory(os_release=release)
    assert inventory.package_manager == "pacman"
    assert inventory.inventory_complete
    installed = dict(inventory.installed_packages)
    assert "glibc" in installed
    assert "pacman" in installed
    assert installed["glibc"]
    assert installed["pacman"]
