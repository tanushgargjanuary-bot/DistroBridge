from __future__ import annotations

import subprocess

from distrobridge.debian import DebianPackage, Dependency
from distrobridge.dependency_resolution import (
    HostInventory,
    analyze_debian_dependencies,
    analyze_elf_strategy,
    collect_host_inventory,
)
from distrobridge.inspection import ElfInfo


def _package(*, architecture: str = "amd64", dependencies=()) -> DebianPackage:
    return DebianPackage(
        "demo", "1.0", architecture, None, None, tuple(dependencies), (), (), (), (), ()
    )


def test_pacman_inventory_is_read_only_and_parsed():
    calls = []

    def runner(command, **kwargs):
        calls.append((command, kwargs))
        return subprocess.CompletedProcess(command, 0, "glibc 2.42-1\ngcc-libs 14.2-1\n", "")

    inventory = collect_host_inventory(
        os_release={"ID": "omarchy"},
        architecture="x86_64",
        which=lambda name: "/usr/bin/pacman" if name == "pacman" else None,
        runner=runner,
    )
    assert inventory.package_manager == "pacman"
    assert dict(inventory.installed_packages)["glibc"] == "2.42-1"
    assert inventory.inventory_complete
    assert calls[0][0] == ["/usr/bin/pacman", "-Q"]
    assert calls[0][1]["timeout"] <= 10


def test_missing_mapped_dependencies_recommend_conditional_container():
    inventory = HostInventory("omarchy", "x86_64", "pacman", (), True)
    report = analyze_debian_dependencies(
        _package(dependencies=((Dependency("libc6"),), (Dependency("libssl3"),))),
        inventory,
    )
    assert report.strategy == "container"
    assert report.evidence_level == "conditional"
    assert set(report.missing) == {"libc6", "libssl3"}
    assert report.host_mutations is False
    assert any("APT" in reason for reason in report.reasons)


def test_installed_mapping_is_unknown_not_proven_satisfied():
    inventory = HostInventory(
        "omarchy", "x86_64", "pacman", (("glibc", "2.42-1"),), True
    )
    report = analyze_debian_dependencies(
        _package(dependencies=((Dependency("libc6"),),)), inventory
    )
    assert report.strategy == "unknown"
    assert report.satisfied == ()
    assert report.unknown == ("libc6",)
    assert "heuristic" in report.dependencies[0].reason


def test_version_constrained_mapping_is_never_claimed_satisfied():
    inventory = HostInventory(
        "omarchy", "x86_64", "pacman", (("glibc", "2.42-1"),), True
    )
    report = analyze_debian_dependencies(
        _package(dependencies=((Dependency("libc6", operator=">=", version="2.34"),),)),
        inventory,
    )
    assert report.strategy == "unknown"
    assert "not compared against non-Debian" in report.dependencies[0].reason



def test_debian_host_checks_version_constraint_but_keeps_abi_unknown():
    inventory = HostInventory(
        "debian", "x86_64", "dpkg-query", (("libc6", "2.36-9"),), True
    )
    report = analyze_debian_dependencies(
        _package(dependencies=((Dependency("libc6", operator=">=", version="2.34"),),)),
        inventory,
    )
    assert report.strategy == "unknown"
    assert report.unknown == ("libc6",)
    assert "version constraint is satisfied" in report.dependencies[0].reason
    assert "ABI compatibility remains unverified" in report.dependencies[0].reason


def test_debian_host_reports_installed_version_below_requirement_as_missing():
    inventory = HostInventory(
        "debian", "x86_64", "dpkg-query", (("libc6", "2.31-13"),), True
    )
    report = analyze_debian_dependencies(
        _package(dependencies=((Dependency("libc6", operator=">=", version="2.34"),),)),
        inventory,
    )
    assert report.strategy == "container"
    assert report.missing == ("libc6",)
    assert "does not satisfy >= 2.34" in report.dependencies[0].reason


def test_arch_host_does_not_compare_pacman_version_to_debian_constraint():
    inventory = HostInventory(
        "omarchy", "x86_64", "pacman", (("glibc", "2.42-1"),), True
    )
    report = analyze_debian_dependencies(
        _package(dependencies=((Dependency("libc6", operator=">=", version="2.34"),),)),
        inventory,
    )
    assert report.strategy == "unknown"
    assert report.unknown == ("libc6",)
    assert "not compared against non-Debian" in report.dependencies[0].reason


def test_architecture_mismatch_is_blocked_even_with_container():
    inventory = HostInventory("omarchy", "aarch64", "pacman", (), True)
    report = analyze_debian_dependencies(_package(architecture="amd64"), inventory)
    assert report.strategy == "blocked"
    assert report.evidence_level == "high"


def test_unmapped_dependency_stays_unknown():
    inventory = HostInventory("omarchy", "x86_64", "pacman", (), True)
    report = analyze_debian_dependencies(
        _package(dependencies=((Dependency("vendor-runtime"),),)), inventory
    )
    assert report.strategy == "unknown"
    assert report.unknown == ("vendor-runtime",)


def test_elf_native_requires_complete_readelf_evidence(tmp_path):
    info = ElfInfo(
        64, "little", "x86_64", None,
        ("libc.so.6",), False, True, "ET_DYN", (), (),
    )
    report = analyze_elf_strategy(
        tmp_path / "fake", host_architecture="x86_64", inspector=lambda _: info
    )
    assert report.strategy == "native"
    assert report.satisfied == ()
    assert report.host_mutations is False


def test_elf_missing_library_recommends_conditional_container():
    info = ElfInfo(
        64, "little", "x86_64", None,
        ("libmissing.so",), False, True, "ET_DYN", ("libmissing.so",), (),
    )
    report = analyze_elf_strategy(
        "/tmp/fake", host_architecture="x86_64", inspector=lambda _: info
    )
    assert report.strategy == "container"
    assert report.missing == ("libmissing.so",)


def test_elf_without_readelf_is_unknown():
    info = ElfInfo(64, "little", "x86_64", None, (), True, False, "ET_DYN")
    report = analyze_elf_strategy(
        "/tmp/fake", host_architecture="x86_64", inspector=lambda _: info
    )
    assert report.strategy == "unknown"


def test_elf_architecture_mismatch_is_blocked():
    info = ElfInfo(64, "little", "AArch64", None, (), True, True, "ET_DYN")
    report = analyze_elf_strategy(
        "/tmp/fake", host_architecture="x86_64", inspector=lambda _: info
    )
    assert report.strategy == "blocked"


def test_architecture_qualified_dependency_remains_unknown():
    inventory = HostInventory("omarchy", "x86_64", "pacman", (("glibc", "2.42-1"),), True)
    report = analyze_debian_dependencies(
        _package(dependencies=((Dependency("libc6", qualifier="any"),),)),
        inventory,
    )
    assert report.strategy == "unknown"
    assert report.unknown == ("libc6",)
    assert "qualifiers" in report.dependencies[0].reason


def test_debian_host_uses_debian_package_names_as_candidates():
    inventory = HostInventory(
        "debian", "x86_64", "dpkg-query", (("libc6", "2.36-9"),), True
    )
    report = analyze_debian_dependencies(
        _package(dependencies=((Dependency("libc6"),),)), inventory
    )
    assert report.strategy == "unknown"
    assert report.unknown == ("libc6",)


def test_32bit_deb_on_x86_64_is_unknown_not_blocked():
    inventory = HostInventory("omarchy", "x86_64", "pacman", (), True)
    report = analyze_debian_dependencies(_package(architecture="i386"), inventory)
    assert report.strategy == "unknown"
    assert "multilib" in report.reasons[0]


def test_unknown_elf_machine_never_gets_native_strategy():
    info = ElfInfo(64, "little", "unknown (999)", None, (), True, True, "ET_EXEC")
    report = analyze_elf_strategy(
        "/tmp/fake", host_architecture="x86_64", inspector=lambda _: info
    )
    assert report.strategy == "unknown"
