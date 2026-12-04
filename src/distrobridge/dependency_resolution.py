"""Evidence-based, read-only dependency and execution strategy analysis.

Package-name mappings are candidate hints only. They never establish ABI compatibility.
"""
from __future__ import annotations

import platform
import shutil
import subprocess
import sys
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from distrobridge.debian import DebianPackage, Dependency
from distrobridge.debian_versions import satisfies_debian_version
from distrobridge.inspection import ElfInfo, inspect_elf

# Debian package -> likely host package candidates. This is deliberately conservative.
MAPPING_VERSION = "1.0"
# Values are discovery hints, not assertions of equivalent versions or ABI.
DEBIAN_TO_HOST: dict[str, tuple[str, ...]] = {
    "libc6": ("glibc",),
    "libgcc-s1": ("gcc-libs",),
    "libstdc++6": ("gcc-libs",),
    "zlib1g": ("zlib",),
    "libssl3": ("openssl",),
    "libssl1.1": ("openssl-1.1", "openssl"),
    "libx11-6": ("libx11",),
    "libxcb1": ("libxcb",),
    "libasound2": ("alsa-lib",),
    "libfreetype6": ("freetype2",),
    "libfontconfig1": ("fontconfig",),
    "libglib2.0-0": ("glib2",),
    "libgtk-3-0": ("gtk3",),
    "libnss3": ("nss",),
    "libcurl4": ("curl",),
    "libdbus-1-3": ("dbus",),
    "libudev1": ("systemd-libs",),
    "libdrm2": ("libdrm",),
    "libxext6": ("libxext",),
    "libxi6": ("libxi",),
    "libxrender1": ("libxrender",),
    "libxtst6": ("libxtst",),
    "libatk1.0-0": ("atk",),
    "libcairo2": ("cairo",),
    "libpango-1.0-0": ("pango",),
}

RUN_TIMEOUT_SECONDS = 10
MAX_COMMAND_OUTPUT = 2 * 1024 * 1024

X86_64_ISA_FLAGS: dict[str, set[str]] = {
    "x86-64-v2": {"cx16", "lahf_lm", "popcnt", "pni", "ssse3", "sse4_1", "sse4_2"},
    "x86-64-v3": {"cx16", "lahf_lm", "popcnt", "pni", "ssse3", "sse4_1", "sse4_2",
                  "avx", "avx2", "bmi1", "bmi2", "f16c", "fma", "abm", "movbe", "xsave"},
    "x86-64-v4": {"cx16", "lahf_lm", "popcnt", "pni", "ssse3", "sse4_1", "sse4_2",
                  "avx", "avx2", "bmi1", "bmi2", "f16c", "fma", "abm", "movbe", "xsave",
                  "avx512f", "avx512bw", "avx512cd", "avx512dq", "avx512vl"},
}


def read_host_cpu_flags(cpuinfo_path: str | Path = "/proc/cpuinfo") -> set[str] | None:
    """Return CPU features common to every reported processor on this Linux host."""
    try:
        content = Path(cpuinfo_path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    processor_flags: list[set[str]] = []
    for line in content.splitlines():
        key, separator, value = line.partition(":")
        if separator and key.strip().lower() in {"flags", "features"}:
            flags = set(value.lower().split())
            if flags:
                processor_flags.append(flags)
    if not processor_flags:
        return None
    # Heterogeneous systems must satisfy the requirement on every schedulable CPU.
    return set.intersection(*processor_flags)


@dataclass(frozen=True)
class HostInventory:
    distribution: str
    architecture: str
    package_manager: str | None
    installed_packages: tuple[tuple[str, str], ...]
    inventory_complete: bool
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True)
class DependencyEvidence:
    package: str
    alternatives: tuple[str, ...]
    status: str
    installed_candidates: tuple[str, ...] = ()
    missing_candidates: tuple[str, ...] = ()
    reason: str = ""


@dataclass(frozen=True)
class CompatibilityCheck:
    name: str
    status: str
    detail: str
    evidence: tuple[str, ...] = ()


@dataclass(frozen=True)
class StrategyReport:
    strategy: str
    evidence_level: str
    reasons: tuple[str, ...]
    satisfied: tuple[str, ...]
    missing: tuple[str, ...]
    conflicting: tuple[str, ...]
    unknown: tuple[str, ...]
    required_actions: tuple[str, ...]
    host_mutations: bool
    limitations: tuple[str, ...]
    dependencies: tuple[DependencyEvidence, ...] = ()
    checks: tuple[CompatibilityCheck, ...] = ()


def _run_readonly(
    command: list[str],
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
) -> subprocess.CompletedProcess[str]:
    result = runner(
        command,
        capture_output=True,
        text=True,
        check=False,
        timeout=RUN_TIMEOUT_SECONDS,
    )
    if len(result.stdout) + len(result.stderr) > MAX_COMMAND_OUTPUT:
        raise RuntimeError("Host inventory command output exceeded the safety limit")
    return result


def collect_host_inventory(
    *,
    os_release: dict[str, str] | None = None,
    architecture: str | None = None,
    which: Callable[[str], str | None] = shutil.which,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
) -> HostInventory:
    """Collect installed package names/versions without refreshing repositories."""
    release = os_release or {}
    distro = release.get("ID", "unknown").lower()
    arch = architecture or platform.machine()
    warnings: list[str] = []
    manager: str | None = None
    packages: dict[str, str] = {}
    complete = False

    if distro in {"arch", "manjaro", "endeavouros", "omarchy"} and which("pacman"):
        manager = "pacman"
        command = [which("pacman") or "pacman", "-Q"]
        try:
            result = _run_readonly(command, runner)
            if result.returncode == 0:
                for line in result.stdout.splitlines():
                    fields = line.split()
                    if len(fields) >= 2:
                        packages[fields[0].split(":", 1)[0]] = fields[1]
                complete = True
            else:
                warnings.append(result.stderr.strip() or "pacman inventory query failed")
        except (OSError, subprocess.TimeoutExpired, RuntimeError) as exc:
            warnings.append(f"pacman inventory unavailable: {exc}")
    elif distro in {"debian", "ubuntu", "linuxmint", "pop"} and which("dpkg-query"):
        manager = "dpkg-query"
        command = [which("dpkg-query") or "dpkg-query", "-W", "-f=${binary:Package}\t${Version}\t${db:Status-Abbrev}\n"]
        try:
            result = _run_readonly(command, runner)
            if result.returncode == 0:
                for line in result.stdout.splitlines():
                    fields = line.split("\t", 2)
                    if len(fields) == 3 and fields[1] not in {"", "<none>"} and fields[2].startswith("ii "):
                        packages[fields[0].split(":", 1)[0]] = fields[1]
                complete = True
            else:
                warnings.append(result.stderr.strip() or "dpkg-query inventory failed")
        except (OSError, subprocess.TimeoutExpired, RuntimeError) as exc:
            warnings.append(f"dpkg-query inventory unavailable: {exc}")
    else:
        warnings.append("No supported read-only host package inventory is available")

    return HostInventory(
        distro, arch, manager, tuple(sorted(packages.items())), complete, tuple(warnings)
    )


def _dependency_evidence(
    dependency: Dependency,
    installed: dict[str, str],
    inventory_complete: bool,
    package_manager: str | None,
) -> DependencyEvidence:
    if dependency.qualifier or dependency.architectures or dependency.profiles:
        return DependencyEvidence(
            dependency.package, (), "unknown",
            reason="Architecture qualifiers and build-profile restrictions are not evaluated in host context",
        )

    candidates = (
        (dependency.package,) if package_manager == "dpkg-query"
        else DEBIAN_TO_HOST.get(dependency.package, ())
    )
    if not candidates:
        return DependencyEvidence(
            dependency.package, (), "unknown", reason="No maintained host-package mapping exists"
        )

    installed_candidates = tuple(candidate for candidate in candidates if candidate in installed)
    missing_candidates = tuple(candidate for candidate in candidates if candidate not in installed)
    if not inventory_complete:
        return DependencyEvidence(
            dependency.package, candidates, "unknown",
            installed_candidates, missing_candidates,
            "Host package inventory is incomplete; installed state cannot be established",
        )
    if installed_candidates:
        versions = ", ".join(f"{name}={installed[name]}" for name in installed_candidates)
        if dependency.version and package_manager == "dpkg-query" and dependency.package in installed:
            try:
                matches = satisfies_debian_version(
                    installed[dependency.package], dependency.operator or "=", dependency.version
                )
            except (ValueError, KeyError):
                return DependencyEvidence(
                    dependency.package, candidates, "unknown", installed_candidates,
                    missing_candidates,
                    f"Installed Debian version {installed[dependency.package]} could not be compared safely.",
                )
            if not matches:
                return DependencyEvidence(
                    dependency.package, candidates, "missing", installed_candidates,
                    missing_candidates,
                    f"Installed Debian version {installed[dependency.package]} does not satisfy "
                    f"{dependency.operator} {dependency.version}.",
                )
            return DependencyEvidence(
                dependency.package, candidates, "unknown", installed_candidates,
                missing_candidates,
                f"Debian version constraint is satisfied ({versions} {dependency.operator} "
                f"{dependency.version}); runtime ABI compatibility remains unverified.",
            )
        qualifier = (
            " Debian version constraints are not compared against non-Debian package versions."
            if dependency.version else ""
        )
        return DependencyEvidence(
            dependency.package, candidates, "unknown", installed_candidates, missing_candidates,
            f"Candidate package(s) present ({versions}); mapping is heuristic, not ABI proof."
            + qualifier,
        )
    return DependencyEvidence(
        dependency.package, candidates, "missing", (), missing_candidates,
        f"No mapped candidate is installed according to {package_manager or 'host inventory'}",
    )


def analyze_debian_dependencies(
    package: DebianPackage, inventory: HostInventory
) -> StrategyReport:
    """Analyze package metadata without installing, executing, or refreshing anything."""
    host_aliases = {
        "x86_64": {"amd64", "x86_64"},
        "amd64": {"amd64", "x86_64"},
        "aarch64": {"arm64", "aarch64"},
        "arm64": {"arm64", "aarch64"},
        "i686": {"i386", "i486", "i586", "i686"},
        "i386": {"i386", "i486", "i586", "i686"},
    }
    host_arch = inventory.architecture.lower()
    package_arch = package.architecture.lower()
    if host_arch in {"x86_64", "amd64"} and package_arch in {"i386", "i486", "i586", "i686"}:
        return StrategyReport(
            "unknown", "low",
            ("A 32-bit x86 package may run on this 64-bit host, but multilib and 32-bit dependency support are not verified.",),
            (), (), (), ("32-bit loader and library architecture",), (),
            False,
            ("A Debian container does not automatically enable 32-bit multiarch or emulate another CPU architecture.",),
        )
    arch_ok = package_arch == "all" or package_arch in host_aliases.get(host_arch, {host_arch})
    if not arch_ok:
        return StrategyReport(
            "blocked", "high",
            (f"Package architecture {package.architecture} does not match host {host_arch}.",),
            (), (), (), (), (), False,
            ("A userspace container does not provide cross-architecture emulation.",),
        )

    installed = dict(inventory.installed_packages)
    evidence: list[DependencyEvidence] = []
    for group in package.pre_depends + package.depends:
        # Alternatives are OR semantics. Record all candidates; a present mapped candidate
        # remains unknown because Debian/host package equivalence is not guaranteed.
        options = [
            _dependency_evidence(item, installed, inventory.inventory_complete, inventory.package_manager)
            for item in group
        ]
        if any(item.status == "unknown" for item in options):
            selected = next(item for item in options if item.status == "unknown")
        elif any(item.status == "missing" for item in options):
            if len(options) == 1:
                selected = options[0]
            else:
                selected = DependencyEvidence(
                    " | ".join(item.package for item in options),
                    tuple(candidate for item in options for candidate in item.alternatives),
                    "missing",
                    missing_candidates=tuple(
                        candidate for item in options for candidate in item.missing_candidates
                    ),
                    reason="No mapped alternative is installed: "
                    + "; ".join(item.reason for item in options if item.reason),
                )
        else:
            selected = options[0]
        evidence.append(selected)

    missing = tuple(item.package for item in evidence if item.status == "missing")
    unknown = tuple(item.package for item in evidence if item.status == "unknown")
    satisfied: tuple[str, ...] = ()
    conflicts = tuple(
        dependency.package
        for group in package.conflicts + package.breaks
        for dependency in group
    )
    limitations = [
        "Package-name mappings are candidate hints; they do not prove ABI or version compatibility.",
        "The .deb payload was not unpacked or executed, so its ELF requirements are not known.",
        "APT satisfiability inside Debian has not been tested; container installation remains conditional.",
        "Virtual package Provides and architecture/profile-conditional dependency semantics are not fully evaluated.",
        "Kernel modules, host drivers, GPU access, system services and hardware integration are outside userspace dependency resolution.",
    ]
    if not inventory.inventory_complete:
        limitations.append("Host package inventory is incomplete.")
    if conflicts:
        limitations.append("Declared Conflicts/Breaks are reported but not fully evaluated against host packages.")

    if not package.depends and not package.pre_depends:
        strategy = "unknown"
        level = "low"
        reasons = ("No Depends/Pre-Depends are declared, but package payload requirements remain uninspected.",)
        actions = ("Inspect package payload metadata before selecting a native execution strategy.",)
    elif missing:
        strategy = "container"
        level = "conditional"
        reasons = (
            "One or more mapped host dependency candidates are absent.",
            "A Debian userspace is the preferred candidate because APT can resolve Debian package dependencies.",
        )
        actions = ("Create or reuse a rootless Debian environment, then let APT validate dependencies during an approved install.",)
    else:
        strategy = "unknown"
        level = "low"
        reasons = (
            "Mapped candidates may be installed, but package-name equivalence does not prove compatible versions or ABI.",
            "The application payload has not been inspected for ELF interpreter and shared-library requirements.",
        )
        actions = ("Inspect payload ELF requirements and verify library ABI/version compatibility before native execution.",)

    if conflicts:
        reasons += ("The package declares Conflicts/Breaks; host conflict satisfiability is not established.",)
    return StrategyReport(
        strategy, level, reasons, satisfied, missing, conflicts, unknown, actions, False,
        tuple(limitations), tuple(evidence),
    )


def _analyze_elf_strategy(
    path: str | Path,
    *,
    host_architecture: str | None = None,
    inspector: Callable[[str | Path], ElfInfo] = inspect_elf,
    cpu_flags: set[str] | None = None,
) -> StrategyReport:
    """Select a strategy from conservative ELF metadata evidence."""
    info = inspector(path)
    host = (host_architecture or platform.machine()).lower()
    aliases = {
        "x86_64": {"x86_64", "amd64"}, "amd64": {"x86_64", "amd64"},
        "aarch64": {"aarch64", "arm64"}, "arm64": {"aarch64", "arm64"},
        "i686": {"x86", "i386"}, "i386": {"x86", "i386"},
    }
    machine_alias = {"x86_64": "x86_64", "AArch64": "aarch64", "x86": "i386"}.get(info.machine)
    if machine_alias is None:
        return StrategyReport(
            "unknown", "low", (f"ELF machine {info.machine!r} is not covered by the architecture compatibility table.",),
            (), (), (), ("ELF architecture compatibility",), (), False,
            ("No architecture-specific compatibility evidence is available.",),
        )
    expected_endian = sys.byteorder
    if info.endian != expected_endian:
        return StrategyReport(
            "blocked", "high",
            (f"ELF byte order {info.endian!r} does not match host byte order {expected_endian!r}.",),
            (), (f"ELF endianness: {info.endian}",), (), (), (),
            False,
            ("A userspace container cannot change host CPU byte order.",),
        )
    expected_bits = {"x86_64": 64, "i386": 32, "aarch64": 64}.get(machine_alias)
    if expected_bits is not None and info.bits != expected_bits:
        return StrategyReport(
            "unknown", "low",
            (f"ELF class ({info.bits}-bit) is unusual for {info.machine}; ABI compatibility is not established.",),
            (), (), (), ("ELF class and ABI compatibility",), (), False,
            ("Do not infer multilib or ILP32 support from the machine name alone.",),
        )
    if machine_alias == "i386" and host in {"x86_64", "amd64"} and info.bits == 32:
        return StrategyReport(
            "unknown", "low",
            ("A 32-bit x86 ELF may run on this 64-bit host, but multilib loader and library support are not verified.",),
            (), (), (), ("32-bit loader and library architecture",), (), False,
            ("The host linker cache may contain libraries for a different ELF class.",),
        )
    if machine_alias not in aliases.get(host, {host}):
        return StrategyReport(
            "blocked", "high", (f"ELF architecture {info.machine} does not match host {host}.",),
            (), (), (), (), (), False,
            ("A Debian userspace container does not emulate another CPU architecture.",),
        )
    if info.isa_level:
        flags = cpu_flags if cpu_flags is not None else read_host_cpu_flags()
        required = X86_64_ISA_FLAGS.get(info.isa_level)
        if machine_alias != "x86_64":
            return StrategyReport("unknown", "low", ("Inconsistent x86 ISA metadata for a non-x86_64 ELF.",),
                (), (), (), ("Inconsistent ELF ISA metadata",), (), False,
                ("GNU x86 ISA properties apply only to x86-64 execution.",))
        if required is None or flags is None:
            return StrategyReport("unknown", "low", ("Host CPU ISA capability could not be established.",),
                (), (), (), ("Host CPU ISA features unavailable",), (), False,
                ("CPU feature evidence is missing or incomplete.",))
        if not required.issubset(flags):
            return StrategyReport("blocked", "high",
                (f"Application requires {info.isa_level}, which the host CPU does not expose.",),
                (), (info.isa_level,), (), (), (), False,
                ("Containers share the host CPU and cannot supply missing instruction-set features.",))
    if info.interpreter_status in {"missing", "incompatible"}:
        detail = (
            "Required ELF interpreter is absent"
            if info.interpreter_status == "missing"
            else "Required ELF interpreter has the wrong ELF class, endianness or machine"
        )
        return StrategyReport(
            "container", "conditional",
            (f"{detail}: {info.interpreter}.",),
            (), (info.interpreter or "ELF interpreter",), (), (), 
            ("Test the executable with a matching userspace interpreter.",), False,
            ("A matching userspace interpreter can be supplied by a compatible container; CPU architecture and kernel interfaces must still match.",),
        )
    if info.interpreter_status == "unknown":
        return StrategyReport(
            "unknown", "low",
            ("The required ELF interpreter exists but its ELF compatibility could not be inspected.",),
            (), (), (), ("ELF interpreter compatibility",), (), False,
            ("Unreadable interpreter metadata is not treated as compatible.",),
        )
    if info.interpreter and info.interpreter_status == "not-checked" and not Path(info.interpreter).exists():
        return StrategyReport(
            "container", "conditional",
            (f"Required ELF interpreter is absent: {info.interpreter}.",),
            (), (info.interpreter,), (), (), ("Test the binary in a compatible userspace.",), False,
            ("A container can provide a userspace interpreter only when CPU architecture and kernel interfaces match.",),
        )
    if info.incompatible:
        incompatible_names = tuple(dict.fromkeys(name for name, _ in info.incompatible))
        paths = tuple(f"{name}: {path}" for name, path in info.incompatible)
        return StrategyReport(
            "container", "conditional",
            ("Candidate shared libraries were found, but their ELF class or machine does not match the application.",),
            (), incompatible_names, (), (), ("Find compatible libraries in a matching userspace.",), False,
            paths + ("A container may provide matching userspace libraries but cannot change CPU architecture.",),
        )
    if info.version_missing:
        missing_versions = tuple(
            f"{library} requires {version}" for library, version in info.version_missing
        )
        return StrategyReport(
            "container", "conditional",
            ("Resolved shared libraries do not export every symbol version required by the application.",),
            (), missing_versions, (), (), ("Test the application in a Debian userspace with matching library versions.",),
            False,
            ("Symbol-version requirements are checked against the selected host library paths; runtime loader search behavior may differ.",),
        )
    if info.missing:
        return StrategyReport(
            "container", "conditional",
            ("One or more required shared-library names are absent from the host linker cache.",),
            (), info.missing, (), (), ("Test required libraries in an isolated compatible userspace.",), False,
            ("Library cache absence is not proof that no compatible library exists in a nonstandard path.",),
        )
    if info.transitive_incompatible:
        names = tuple(dict.fromkeys(name for name, _ in info.transitive_incompatible))
        return StrategyReport(
            "container", "conditional",
            ("Transitive shared-library dependencies resolve only to incompatible ELF architectures.",),
            (), names, (), (), ("Use a userspace with matching library architectures.",), False,
            tuple(f"{name}: {path}" for name, path in info.transitive_incompatible)
            + ("The dependency graph was inspected without loading libraries.",),
        )
    if info.transitive_missing:
        return StrategyReport(
            "container", "conditional",
            ("One or more transitive shared-library dependencies are absent from the host search paths.",),
            (), info.transitive_missing, (), (), ("Validate the complete dependency closure in an isolated compatible userspace.",),
            False,
            ("Transitive lookup approximates loader search paths; runtime environment variables and all loader rules are not reproduced.",),
        )
    if info.transitive_version_missing:
        missing_versions = tuple(
            f"{library} requires {version}" for library, version in info.transitive_version_missing
        )
        return StrategyReport(
            "container", "conditional",
            ("Transitive shared libraries require symbol versions absent from selected host libraries.",),
            (), missing_versions, (), (), ("Validate the complete library ABI closure in a compatible userspace.",),
            False,
            ("Symbol-version presence is metadata evidence, not proof of function-level ABI compatibility.",),
        )
    if info.transitive_unknown:
        return StrategyReport(
            "unknown", "low",
            ("The transitive shared-library dependency graph could not be fully inspected.",),
            (), (), (), info.transitive_unknown, (), False,
            ("A bounded readelf inspection failed or reached a dependency graph limit; native execution is not confirmed.",),
        )
    if info.transitive_version_unknown:
        return StrategyReport(
            "unknown", "low",
            ("Symbol-version compatibility for one or more transitive libraries could not be verified.",),
            (), (), (), info.transitive_version_unknown, (), False,
            ("Incomplete transitive symbol-version evidence cannot support a native recommendation.",),
        )
    if info.version_unknown or not info.version_checked:
        return StrategyReport(
            "unknown", "low",
            ("ELF symbol-version compatibility could not be fully verified.",),
            (), (), (), info.version_unknown or ("ELF symbol-version evidence incomplete",), (),
            False,
            ("Missing version definitions are not treated as proven incompatibility when readelf evidence is incomplete.",),
        )
    if "Shared object file" in info.elf_type or info.elf_type.startswith("ET_REL"):
        return StrategyReport(
            "unknown", "low", ("ELF metadata does not establish a directly executable program.",),
            (), (), (), ("ELF file may be a shared object or relocatable object",), (), False,
            ("A shared object or relocatable object is not a directly launchable application.",),
        )
    if not info.readelf_available or info.warnings:
        return StrategyReport(
            "unknown", "low",
            ("ELF dependency evidence is incomplete; native execution cannot be confirmed.",),
            (), (), (), ("ELF dependency/interpreter evidence incomplete",), (),
            False, tuple(info.warnings) or ("readelf inspection is unavailable.",),
        )
    return StrategyReport(
        "native", "high",
        ("ELF architecture, interpreter and declared shared-library requirements appear available.",),
        tuple(f"{name} => {path}" for name, path in info.resolved), (), (), (), (), False,
        ("Runtime behavior, symbol-version compatibility and optional dlopen dependencies are not guaranteed.",),
    )


def _elf_compatibility_checks(
    info: ElfInfo, host: str, cpu_flags: set[str] | None
) -> tuple[CompatibilityCheck, ...]:
    aliases = {
        "x86_64": {"x86_64", "amd64"}, "amd64": {"x86_64", "amd64"},
        "aarch64": {"aarch64", "arm64"}, "arm64": {"aarch64", "arm64"},
        "i686": {"x86", "i386"}, "i386": {"x86", "i386"},
    }
    machine = {"x86_64": "x86_64", "AArch64": "aarch64", "x86": "i386"}.get(info.machine)
    if machine is None:
        architecture_status, architecture_detail = "unknown", "ELF machine is not covered by the compatibility table."
    elif info.endian != sys.byteorder:
        architecture_status, architecture_detail = "fail", (
            f"ELF byte order {info.endian!r} does not match host {sys.byteorder!r}."
        )
    elif info.bits != {"x86_64": 64, "aarch64": 64, "i386": 32}.get(machine):
        architecture_status, architecture_detail = "unknown", (
            f"{info.bits}-bit ELF class is not validated for {machine}."
        )
    elif machine == "i386" and host in {"x86_64", "amd64"} and info.bits == 32:
        architecture_status, architecture_detail = "unknown", "32-bit compatibility requires multilib loader and library validation."
    elif machine not in aliases.get(host, {host}):
        architecture_status, architecture_detail = "fail", f"{info.machine} does not match host {host}."
    else:
        architecture_status, architecture_detail = "pass", "ELF machine matches the host architecture."

    if not info.isa_checked:
        isa_status, isa_detail = "unknown", "GNU property notes were not verified."
    elif not info.isa_level:
        isa_status, isa_detail = "not_applicable", "No GNU x86 ISA requirement declared."
    else:
        required = X86_64_ISA_FLAGS.get(info.isa_level)
        if required is None or cpu_flags is None:
            isa_status, isa_detail = "unknown", "Required ISA level or effective host CPU flags are unavailable."
        elif required.issubset(cpu_flags):
            isa_status, isa_detail = "pass", f"Host exposes the required {info.isa_level} feature set."
        else:
            isa_status, isa_detail = "fail", f"Host lacks features required by {info.isa_level}."

    if not info.readelf_available:
        interpreter_status, interpreter_detail = "unknown", "PT_INTERP metadata was not inspected."
    elif not info.interpreter:
        interpreter_status, interpreter_detail = "not_applicable", "ELF does not request a program interpreter."
    else:
        interpreter_status = {
            "compatible": "pass", "missing": "fail", "incompatible": "fail",
            "unknown": "unknown", "not-checked": "unknown",
        }.get(info.interpreter_status, "unknown")
        interpreter_detail = f"Interpreter status: {info.interpreter_status} ({info.interpreter})."

    if not info.readelf_available:
        direct_status = "unknown"
    elif info.missing or info.incompatible:
        direct_status = "fail"
    elif not info.needed:
        direct_status = "not_applicable"
    elif any(
        "Relative DT_NEEDED path depends on runtime working directory" in warning
        for warning in info.warnings
    ):
        direct_status = "unknown"
    elif not any(
        "readelf" in warning.lower() for warning in info.warnings
    ):
        direct_status = "pass"
    else:
        direct_status = "unknown"

    if not info.readelf_available:
        transitive_status = "unknown"
    elif info.transitive_missing or info.transitive_incompatible:
        transitive_status = "fail"
    elif info.transitive_unknown or info.missing or info.incompatible:
        transitive_status = "unknown"
    elif info.resolved:
        transitive_status = "pass"
    else:
        transitive_status = "not_applicable"

    if not info.readelf_available:
        version_status = "unknown"
    elif info.version_missing or info.transitive_version_missing:
        version_status = "fail"
    elif (info.version_unknown or info.transitive_version_unknown or not info.version_checked
          or info.missing or info.incompatible):
        version_status = "unknown"
    elif info.needed and info.resolved:
        version_status = "pass"
    else:
        version_status = "not_applicable"

    return (
        CompatibilityCheck("architecture", architecture_status, architecture_detail),
        CompatibilityCheck("cpu_isa", isa_status, isa_detail),
        CompatibilityCheck("interpreter", interpreter_status, interpreter_detail),
        CompatibilityCheck(
            "direct_libraries",
            direct_status,
            "Direct DT_NEEDED library resolution.",
            info.missing
            + tuple(
                warning for warning in info.warnings
                if "Relative DT_NEEDED path depends on runtime working directory" in warning
            ),
        ),
        CompatibilityCheck("transitive_libraries", transitive_status,
                           "Bounded recursive DT_NEEDED dependency closure.",
                           info.transitive_missing
                           + tuple(f"{name}: {path}" for name, path in info.transitive_incompatible)
                           + info.transitive_unknown),
        CompatibilityCheck("symbol_versions", version_status,
                           "Required non-weak symbol-version names.", 
                           tuple(f"{name}:{version}" for name, version in info.version_missing)
                           + info.version_unknown
                           + tuple(f"{name}:{version}" for name, version in info.transitive_version_missing)
                           + info.transitive_version_unknown),
    )


def analyze_elf_strategy(
    path: str | Path,
    *,
    host_architecture: str | None = None,
    inspector: Callable[[str | Path], ElfInfo] = inspect_elf,
    cpu_flags: set[str] | None = None,
) -> StrategyReport:
    """Build one structured preflight report from a single ELF inspection."""
    info = inspector(path)
    host = (host_architecture or platform.machine()).lower()
    effective_flags = cpu_flags
    if effective_flags is None and info.isa_level:
        effective_flags = read_host_cpu_flags()
    report = _analyze_elf_strategy(
        path, host_architecture=host, inspector=lambda _: info, cpu_flags=effective_flags
    )
    checks = _elf_compatibility_checks(info, host, effective_flags)
    return replace(report, checks=checks)


def strategy_dict(report: StrategyReport) -> dict[str, object]:
    return asdict(report)
