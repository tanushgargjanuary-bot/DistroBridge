"""Structured, read-only diagnostics and explicitly approved safe repairs."""
from __future__ import annotations

import re
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path

from distrobridge.containers import (
    _container,
    _inspect,
    _session_enabled,
    _session_metadata,
    _validate_forwarded_session,
    detect_container_engine,
    environment_container_name,
)
from distrobridge.detection import detect_file
from distrobridge.inspection import inspect_elf, inspect_jar
from distrobridge.registry import Application, load_registry
from distrobridge.runtimes import discover_java


@dataclass(frozen=True)
class Finding:
    code: str
    severity: str
    subject: str
    message: str
    evidence: tuple[str, ...]
    diagnosable: bool
    repairable: bool
    safe_to_automate: bool
    requires_user_action: bool
    recommended_action: str


def _finding(code: str, severity: str, subject: str, message: str,
             evidence: tuple[str, ...] = (), *, repairable: bool = False,
             safe: bool = False, user: bool = True, action: str = "") -> Finding:
    return Finding(code, severity, subject, message, evidence, True,
                   repairable, safe, user, action)


def diagnose_application(app: Application) -> list[Finding]:
    findings: list[Finding] = []
    subject = app.app_id
    can_repair_desktop = (
        app.backend == "native" and bool(app.artifact_path)
        and Path(app.artifact_path).is_file()
    )
    if not app.installed:
        findings.append(_finding(
            "APP_MARKED_UNAVAILABLE", "warning", subject,
            "Registry marks this application as unavailable.",
            ("installed=false",), action="Verify the application payload, then update its registry state.",
        ))
    if app.backend == "native" and app.working_directory and not Path(app.working_directory).is_dir():
        findings.append(_finding(
            "WORKING_DIRECTORY_MISSING", "error", subject,
            "The configured working directory does not exist.",
            (app.working_directory,), action="Restore the directory or register a valid working directory.",
        ))
    if app.icon_source and not Path(app.icon_source).is_file():
        findings.append(_finding(
            "ICON_SOURCE_MISSING", "warning", subject,
            "The original icon source is no longer available; the installed desktop icon may still work.",
            (app.icon_source,), action="Provide a replacement PNG or SVG icon if required.",
        ))
    if app.desktop_entry:
        entry = Path(app.desktop_entry)
        if not entry.is_file():
            findings.append(_finding(
                "DESKTOP_ENTRY_MISSING", "warning", subject,
                "The registered DistroBridge desktop entry is missing.",
                (str(entry),), repairable=can_repair_desktop, safe=can_repair_desktop, user=not can_repair_desktop,
                action="Recreate the DistroBridge-owned desktop entry.",
            ))
    elif app.installed:
        findings.append(_finding(
            "DESKTOP_ENTRY_NOT_INSTALLED", "info", subject,
            "No desktop entry is registered for this application.",
            (), repairable=can_repair_desktop, safe=can_repair_desktop, user=not can_repair_desktop,
            action="Install a desktop entry if menu integration is wanted.",
        ))

    if app.backend == "native":
        path = Path(app.artifact_path or "")
        if not path.is_file():
            findings.append(_finding(
                "NATIVE_ARTIFACT_MISSING", "error", subject,
                "The registered application artifact is missing.",
                (str(path),), action="Restore the artifact or remove the stale registration manually.",
            ))
            return findings
        try:
            detected = detect_file(path)
            if detected.format in {"elf", "appimage"}:
                info = inspect_elf(path)
                if info.interpreter and not Path(info.interpreter).exists():
                    findings.append(_finding(
                        "ELF_INTERPRETER_MISSING", "error", subject,
                        "The ELF interpreter required by this application is absent.",
                        (info.interpreter,), action="Use a compatible userspace or install the distribution package providing this interpreter.",
                    ))
                if info.missing:
                    findings.append(_finding(
                        "ELF_SHARED_LIBRARIES_MISSING", "error", subject,
                        "One or more declared shared libraries could not be resolved on the host.",
                        tuple(info.missing), action="Review the compatibility report; use a compatible container where appropriate.",
                    ))
                if not info.readelf_available:
                    findings.append(_finding(
                        "READELF_UNAVAILABLE", "warning", subject,
                        "ELF dependency inspection is incomplete because readelf is unavailable.",
                        info.warnings, action="Install binutils using your distribution's package manager, then rerun diagnostics.",
                    ))
                for warning in info.warnings:
                    findings.append(_finding(
                        "ELF_INSPECTION_INCOMPLETE", "warning", subject,
                        warning, (str(path),), action="Treat the dependency result as incomplete.",
                    ))
            elif detected.format == "jar":
                jar = inspect_jar(path)
                runtimes = discover_java()
                if not jar.main_class:
                    findings.append(_finding(
                        "JAR_NO_MAIN_CLASS", "error", subject,
                        "The JAR has no Main-Class manifest entry and cannot be launched with java -jar.",
                        (str(path),), action="Use the vendor's documented launch command or obtain an executable JAR.",
                    ))
                elif not runtimes:
                    findings.append(_finding(
                        "JAVA_RUNTIME_MISSING", "error", subject,
                        "No Java runtime was found on the host.",
                        (), action="Install a suitable JRE/JDK using your distribution's package manager.",
                    ))
                elif jar.minimum_java_major and not any(
                    runtime.major is None or runtime.major >= jar.minimum_java_major
                    for runtime in runtimes
                ):
                    findings.append(_finding(
                        "JAVA_VERSION_TOO_OLD", "error", subject,
                        f"JAR requires Java {jar.minimum_java_major}+ but no compatible runtime was found.",
                        tuple(str(runtime.version) for runtime in runtimes),
                        action="Install a Java runtime matching the JAR's minimum version.",
                    ))
        except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
            findings.append(_finding(
                "ARTIFACT_INSPECTION_FAILED", "warning", subject,
                "Artifact metadata could not be fully inspected.",
                (type(exc).__name__, str(exc)[:240]),
                action="Verify the artifact is readable and supported, then rerun diagnostics.",
            ))
    elif app.backend == "container":
        engine = detect_container_engine()
        if engine is None:
            findings.append(_finding(
                "ROOTLESS_CONTAINER_ENGINE_MISSING", "error", subject,
                "No supported rootless Podman or Docker engine is available.",
                (), action="Configure rootless Podman or rootless Docker; DistroBridge will not use a rootful daemon.",
            ))
            return findings
        family = app.environment_family or "debian"
        if family not in {"debian", "fedora"}:
            findings.append(_finding(
                "CONTAINER_FAMILY_UNSUPPORTED", "error", subject,
                f"The registered environment family {family!r} is unsupported.",
                (family,), action="Re-register the application against a supported environment.",
            ))
            return findings
        if family == "fedora" and engine.kind != "podman":
            findings.append(_finding(
                "FEDORA_REQUIRES_PODMAN", "error", subject,
                "Fedora applications require a rootless Podman environment.",
                (engine.kind,), action="Configure rootless Podman and retry.",
            ))
            return findings
        container_name = environment_container_name(app.environment or "")
        try:
            image = _inspect(engine, container_name, "{{.Config.Image}}")
            if image is None:
                findings.append(_finding(
                    "CONTAINER_ENVIRONMENT_MISSING", "error", subject,
                    "The registered container environment does not exist or cannot be inspected.",
                    (container_name,), action="Recreate the environment after confirming that its data is no longer needed.",
                ))
                return findings
            label = _inspect(
                engine, container_name, '{{index .Config.Labels "io.distrobridge.family"}}',
            )
            if family == "fedora" and label != "fedora":
                findings.append(_finding(
                    "CONTAINER_FAMILY_MISMATCH", "error", subject,
                    "The registered application expects Fedora, but the container ownership label does not match.",
                    (container_name, str(label)), action="Use the correct Fedora environment or re-register the application.",
                ))
                return findings
            if family == "debian" and label not in (None, "", "<no value>", "debian"):
                findings.append(_finding(
                    "CONTAINER_FAMILY_MISMATCH", "error", subject,
                    "The registered application expects Debian, but the container ownership label does not match.",
                    (container_name, str(label)), action="Use the correct Debian environment or re-register the application.",
                ))
                return findings
            state = _inspect(engine, container_name, "{{.State.Running}}")
            if state is None:
                findings.append(_finding(
                    "CONTAINER_ENVIRONMENT_MISSING", "error", subject,
                    "The registered container environment cannot be inspected.",
                    (container_name,), action="Check the rootless container engine.",
                ))
                return findings
            if state.lower() != "true":
                findings.append(_finding(
                    "CONTAINER_ENVIRONMENT_STOPPED", "warning", subject,
                    "The registered container environment exists but is stopped.",
                    (container_name,), action="Start the environment using the approved environment create command.",
                ))
                return findings
            release = _container(
                engine, "exec", container_name, "cat", "/etc/os-release", timeout=12,
            )
            expected_id = "fedora" if family == "fedora" else "debian"
            if release.returncode != 0 or not re.search(
                rf"(?m)^ID={expected_id}$", release.stdout,
            ):
                findings.append(_finding(
                    "CONTAINER_FAMILY_MISMATCH", "error", subject,
                    f"The environment does not report the expected {expected_id.title()} userspace.",
                    (container_name,), action="Do not launch through this environment; inspect or recreate it.",
                ))
                return findings
            executable = _container(
                engine, "exec", container_name, "test", "-x", app.executable or "",
                timeout=12,
            )
            if executable.returncode != 0:
                findings.append(_finding(
                    "CONTAINER_EXECUTABLE_MISSING", "error", subject,
                    f"The registered executable is not present or executable in the {expected_id.title()} container.",
                    (app.executable or "",), action="Install the application package in this environment or correct the executable path.",
                ))

            if app.working_directory:
                directory = _container(
                    engine, "exec", container_name, "test", "-d",
                    app.working_directory, timeout=12,
                )
                if directory.returncode != 0:
                    findings.append(_finding(
                        "WORKING_DIRECTORY_MISSING", "error", subject,
                        f"The configured working directory does not exist inside the {expected_id.title()} container.",
                        (app.working_directory,),
                        action="Restore the directory inside the container or register a valid working directory.",
                    ))

            if family == "fedora":
                metadata = _session_metadata(engine, container_name)
                if (
                    _session_enabled(metadata, "wayland")
                    or _session_enabled(metadata, "pipewire")
                ):
                    try:
                        _validate_forwarded_session(engine, container_name, metadata)
                    except (OSError, PermissionError, RuntimeError, ValueError) as exc:
                        findings.append(_finding(
                            "FEDORA_SESSION_STALE", "error", subject,
                            "The Fedora environment's forwarded desktop/audio session is stale or no longer matches the active host session.",
                            (type(exc).__name__, str(exc)[:240]),
                            action="Remove and recreate the Fedora environment from the current desktop session.",
                        ))
        except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
            findings.append(_finding(
                "CONTAINER_DIAGNOSTIC_FAILED", "warning", subject,
                "The container environment could not be checked completely.",
                (type(exc).__name__,), action="Check the container engine and retry.",
            ))
    return findings


def diagnose_registry() -> list[Finding]:
    try:
        applications = load_registry()
    except (OSError, ValueError, TypeError) as exc:
        return [_finding(
            "REGISTRY_UNREADABLE", "critical", "application-registry",
            "The application registry could not be safely loaded; it was not modified.",
            (type(exc).__name__, str(exc)[:240]),
            action="Back up the registry and inspect the reported parse/schema error manually.",
        )]
    findings: list[Finding] = []
    for app in applications.values():
        findings.extend(diagnose_application(app))
    return findings


def repair_plan(findings: list[Finding]) -> list[dict[str, object]]:
    return [
        {
            "code": item.code,
            "subject": item.subject,
            "action": item.recommended_action,
            "safe_to_automate": item.safe_to_automate,
            "requires_approval": item.safe_to_automate,
        }
        for item in findings if item.repairable
    ]


def finding_dict(item: Finding) -> dict[str, object]:
    return asdict(item)
