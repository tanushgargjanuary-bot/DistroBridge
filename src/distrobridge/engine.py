"""Unified native execution pipeline. Inspection is separate from execution."""
from __future__ import annotations

import os
import platform
import subprocess
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path

from distrobridge.config import load_config
from distrobridge.detection import detect_file
from distrobridge.inspection import inspect_elf, inspect_jar
from distrobridge.runtimes import discover_java


@dataclass(frozen=True)
class ExecutionPlan:
    path: str
    format: str
    strategy: str
    command: tuple[str, ...]
    warnings: tuple[str, ...] = ()


def _is_executable_elf(elf: object) -> bool:
    elf_type = getattr(elf, "elf_type", "")
    interpreter = getattr(elf, "interpreter", None)
    return elf_type.startswith("ET_EXEC") or (
        elf_type.startswith("ET_DYN")
        and ("position-independent executable" in elf_type.lower() or interpreter is not None)
    )


def _runtime_paths(config: dict[str, object]) -> tuple[str, ...]:
    raw = config.get("java_paths", [])
    if not isinstance(raw, list) or not all(isinstance(item, str) for item in raw):
        raise ValueError("config java_paths must be a list of executable paths")
    return tuple(raw)


def plan_execution(path: str | Path, config_path_override: Path | None = None) -> ExecutionPlan:
    target = Path(path).expanduser().resolve(strict=True)
    if not target.is_file():
        raise IsADirectoryError(target)
    detection = detect_file(target)
    config = load_config(config_path_override)
    if detection.format == "jar":
        info = inspect_jar(target)
        if not info.main_class:
            raise RuntimeError("This JAR has no Main-Class manifest entry and cannot be launched with java -jar")
        runtimes = discover_java(_runtime_paths(config))
        if not runtimes:
            raise RuntimeError("No Java runtime found. Install a suitable JRE/JDK, then retry.")
        preferred = config.get("preferred_java_major")
        if preferred is not None and (not isinstance(preferred, int) or isinstance(preferred, bool) or preferred < 1):
            raise ValueError("config preferred_java_major must be a positive integer")
        candidates = [r for r in runtimes if r.major is None or r.major >= (info.minimum_java_major or 1)]
        if not candidates:
            raise RuntimeError(f"JAR requires Java {info.minimum_java_major}+; installed runtimes are too old")
        selected = next((r for r in candidates if r.major == preferred), None) if isinstance(preferred, int) else None
        if preferred is not None and selected is None:
            raise RuntimeError(f"Configured Java {preferred} runtime is unavailable or incompatible with this JAR")
        selected = selected or candidates[0]
        warnings = ("Could not infer a minimum Java version from class files",) if info.minimum_java_major is None else ()
        return ExecutionPlan(str(target), "jar", "java", (selected.executable, "-jar", str(target)), warnings)
    if detection.format == "appimage":
        if detection.confidence != "high":
            raise RuntimeError("AppImage signature is not confirmed; refusing to execute an unverified ELF file")
        elf = inspect_elf(target)
        host_machine = platform.machine()
        host_arch = {
            "x86_64": "x86_64", "amd64": "x86_64", "aarch64": "AArch64",
            "arm64": "AArch64", "i386": "x86", "i686": "x86",
        }.get(host_machine.lower(), host_machine)
        if elf.machine not in (host_arch, "unknown"):
            raise RuntimeError(f"Architecture mismatch: AppImage is {elf.machine}, host is {host_arch}")
        if not _is_executable_elf(elf):
            raise RuntimeError(f"AppImage ELF type is not confirmed as executable: {elf.elf_type}")
        warnings = list(elf.warnings)
        if not os.access(target, os.X_OK):
            raise PermissionError(f"AppImage is not executable: {target}. Run chmod +x {target} after verifying its source.")
        return ExecutionPlan(str(target), "appimage", "native", (str(target),), tuple(warnings))
    if detection.format == "elf":
        elf = inspect_elf(target)
        host_machine = platform.machine()
        host_arch = {
            "x86_64": "x86_64", "amd64": "x86_64", "aarch64": "AArch64",
            "arm64": "AArch64", "i386": "x86", "i686": "x86",
        }.get(host_machine.lower(), host_machine)
        if elf.machine not in (host_arch, "unknown"):
            raise RuntimeError(f"Architecture mismatch: binary is {elf.machine}, host is {host_arch}")
        if not _is_executable_elf(elf):
            raise RuntimeError(f"ELF type is not confirmed as executable: {elf.elf_type}")
        if elf.interpreter and not Path(elf.interpreter).exists():
            raise RuntimeError(f"Required ELF interpreter is missing: {elf.interpreter}")
        if elf.missing:
            raise RuntimeError("Missing shared libraries: " + ", ".join(elf.missing))
        if not os.access(target, os.X_OK):
            raise PermissionError(f"ELF file is not executable: {target}")
        return ExecutionPlan(str(target), "elf", "native", (str(target),), tuple(elf.warnings))
    raise RuntimeError(f"No native execution handler for detected format: {detection.format}")


def execute_plan(
    plan: ExecutionPlan, args: Sequence[str] = (), *,
    timeout: float | None = None, cwd: Path | None = None,
) -> int:
    """Run an approved plan. Never invokes a shell or elevates privileges."""
    completed = subprocess.run([*plan.command, *args], check=False, timeout=timeout, cwd=cwd)
    return completed.returncode


def plan_dict(plan: ExecutionPlan) -> dict[str, object]:
    return asdict(plan)
