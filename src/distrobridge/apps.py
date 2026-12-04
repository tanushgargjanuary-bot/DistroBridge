"""Application registration, launch dispatch and removal workflows."""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import asdict, replace
from pathlib import Path

from distrobridge.containers import (
    detect_container_engine,
    environment_container_name,
    run_application,
)
from distrobridge.desktop import install_desktop_entry, remove_desktop_entry
from distrobridge.detection import detect_file
from distrobridge.engine import execute_plan, plan_execution
from distrobridge.fedora import run_fedora_application, validate_fedora_executable
from distrobridge.registry import (
    Application,
    get_application,
    load_registry,
    register_application,
    save_registry,
    unregister_application,
)


def _resolve_icon_source(icon_path: str | None) -> str | None:
    if icon_path is None:
        return None
    source = Path(icon_path).expanduser()
    if source.is_symlink():
        raise ValueError("Icon source must not be a symbolic link")
    resolved = source.resolve(strict=True)
    if not resolved.is_file() or resolved.suffix.lower() not in {".png", ".svg"}:
        raise ValueError("Icon source must be a regular PNG or SVG file")
    return str(resolved)


def register_native(
    app_id: str,
    name: str,
    artifact_path: str | Path,
    *,
    arguments: Sequence[str] = (),
    working_directory: str | None = None,
    icon_path: str | None = None,
    terminal: bool = False,
) -> Application:
    artifact = Path(artifact_path).expanduser().resolve(strict=True)
    if not artifact.is_file():
        raise ValueError("Application artifact must be a regular file")
    detected = detect_file(artifact)
    if detected.format not in {"elf", "appimage", "jar"}:
        raise ValueError(f"Unsupported native application artifact: {detected.format}")
    if working_directory is not None:
        directory = Path(working_directory).expanduser().resolve(strict=True)
        if not directory.is_dir():
            raise ValueError("Working directory must be an existing directory")
        working_directory = str(directory)
    app = Application(
        app_id=app_id,
        name=name,
        backend="native",
        artifact_path=str(artifact),
        arguments=tuple(arguments),
        working_directory=working_directory,
        icon_source=_resolve_icon_source(icon_path),
        terminal=terminal,
    )
    register_application(app)
    return app


def register_container(
    app_id: str,
    name: str,
    environment: str,
    executable: str,
    *,
    arguments: Sequence[str] = (),
    working_directory: str | None = None,
    icon_path: str | None = None,
    terminal: bool = False,
) -> Application:
    if not executable.startswith(("/usr/bin/", "/usr/games/", "/opt/")) or ".." in Path(executable).parts:
        raise ValueError("Container executable must be under /usr/bin, /usr/games or /opt")
    if working_directory is not None and (
        not working_directory.startswith("/") or ".." in Path(working_directory).parts
    ):
        raise ValueError("Container working directory must be a safe absolute path")
    environment_container_name(environment)
    app = Application(
        app_id=app_id,
        name=name,
        backend="container",
        environment=environment,
        executable=executable,
        arguments=tuple(arguments),
        working_directory=working_directory,
        icon_source=icon_path,
        terminal=terminal,
    )
    register_application(app)
    return app


def register_fedora(
    app_id: str,
    name: str,
    environment: str,
    executable: str,
    *,
    arguments: Sequence[str] = (),
    working_directory: str | None = None,
    icon_path: str | None = None,
    terminal: bool = False,
) -> Application:
    """Register an executable in an existing DistroBridge Fedora environment."""
    container_name = environment_container_name(environment)
    engine = detect_container_engine()
    if engine is None:
        raise RuntimeError("Rootless Podman is required for Fedora applications")
    validate_fedora_executable(engine, container_name, executable, working_directory)
    if working_directory is not None and (
        not working_directory.startswith("/") or ".." in Path(working_directory).parts
    ):
        raise ValueError("Fedora working directory must be a safe absolute path")
    app = Application(
        app_id=app_id,
        name=name,
        backend="fedora",
        environment=environment,
        executable=executable,
        arguments=tuple(arguments),
        working_directory=working_directory,
        icon_source=_resolve_icon_source(icon_path),
        terminal=terminal,
    )
    register_application(app)
    return app


def launch_application(app_id: str, arguments: Sequence[str] = ()) -> int:
    app = get_application(app_id)
    if not app.installed:
        raise RuntimeError(f"Application is marked unavailable: {app_id}")
    combined_arguments = (*app.arguments, *arguments)
    if app.backend == "native":
        if not app.artifact_path:
            raise ValueError("Native application registry entry has no artifact path")
        plan = plan_execution(app.artifact_path)
        cwd = None
        if app.working_directory:
            cwd = Path(app.working_directory).expanduser().resolve(strict=True)
            if not cwd.is_dir():
                raise ValueError("Registered working directory is no longer a directory")
        return execute_plan(plan, combined_arguments, cwd=cwd)
    if app.backend in {"container", "fedora"}:
        if not app.environment or not app.executable:
            raise ValueError("Container application registry entry is incomplete")
        engine = detect_container_engine()
        if engine is None:
            raise RuntimeError("A supported rootless Podman or Docker engine is required")
        if app.backend == "fedora":
            return run_fedora_application(
                engine,
                environment_container_name(app.environment),
                app.executable,
                combined_arguments,
                working_directory=app.working_directory,
                interactive=app.terminal,
            )
        return run_application(
            engine,
            environment_container_name(app.environment),
            app.executable,
            combined_arguments,
            working_directory=app.working_directory,
            interactive=app.terminal,
        )
    raise ValueError(f"Unsupported registered backend: {app.backend}")


def install_app_desktop(app_id: str, icon_source: str | None = None) -> Application:
    app = get_application(app_id)
    desktop_path, icon_path = install_desktop_entry(
        app, icon_source=icon_source or app.icon_source or app.icon_path
    )
    updated = replace(app, desktop_entry=desktop_path, icon_path=icon_path)
    applications = load_registry()
    applications[app_id] = updated
    save_registry(applications)
    return updated


def remove_app_desktop(app_id: str) -> Application:
    app = get_application(app_id)
    remove_desktop_entry(app)
    updated = replace(app, desktop_entry=None, icon_path=None)
    applications = load_registry()
    applications[app_id] = updated
    save_registry(applications)
    return updated


def remove_application(app_id: str) -> Application:
    app = get_application(app_id)
    if app.desktop_entry or app.icon_path:
        remove_desktop_entry(app)
    return unregister_application(app_id)


def list_applications() -> list[dict[str, object]]:
    return [asdict(app) for app in load_registry().values()]
