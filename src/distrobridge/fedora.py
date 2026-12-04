"""Rootless Podman Fedora userspace operations for RPM applications."""
from __future__ import annotations

import re
import subprocess
from collections.abc import Sequence
from pathlib import Path

from distrobridge.containers import (
    ContainerEngine,
    Environment,
    _container,
    _inspect,
    _validate_engine,
    environment_container_name,
)

DEFAULT_FEDORA_IMAGE = "quay.io/fedora/fedora:45"


def _validate_fedora_engine(engine: ContainerEngine) -> None:
    _validate_engine(engine)
    if engine.kind != "podman":
        raise PermissionError("RPM/Fedora environments currently require rootless Podman")


def _assert_fedora(engine: ContainerEngine, container_name: str) -> None:
    family = _inspect(engine, container_name, '{{index .Config.Labels "io.distrobridge.family"}}')
    if family != "fedora":
        raise RuntimeError("Selected container is not a DistroBridge Fedora environment")
    result = _container(engine, "exec", container_name, "cat", "/etc/os-release", timeout=15)
    if result.returncode != 0 or not re.search(r"(?m)^ID=fedora$", result.stdout):
        raise RuntimeError("Selected environment is not a Fedora userspace; refusing RPM operations")


def create_fedora_environment(
    engine: ContainerEngine,
    name: str,
    image: str = DEFAULT_FEDORA_IMAGE,
    *,
    approved: bool = False,
) -> Environment:
    if not approved:
        raise PermissionError("Creating a Fedora environment requires explicit approval")
    _validate_fedora_engine(engine)
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._:/-]{0,127}", image):
        raise ValueError("Invalid Fedora image reference")

    container_name = environment_container_name(name)
    running = _inspect(engine, container_name, "{{.State.Running}}")
    if running is not None:
        if running.lower() != "true":
            started = _container(engine, "start", container_name)
            if started.returncode != 0:
                raise RuntimeError(started.stderr.strip() or "Could not start Fedora environment")
        existing_image = _inspect(engine, container_name, "{{.Config.Image}}") or image
        _assert_fedora(engine, container_name)
        return Environment(name, container_name, existing_image, True, family="fedora")

    args = [
        "run", "--detach", "--name", container_name, "--hostname", container_name,
        "--pull=missing", "--security-opt=no-new-privileges", "--cap-drop=ALL",
        "--cap-add=CHOWN,DAC_OVERRIDE,FOWNER,FSETID,SETGID,SETUID",
        "--pids-limit=256", "--memory=2g", "--memory-swap=2g", "--cpus=2",
        "--init", "--ipc=private", "--uts=private", "--network=slirp4netns",
        "--userns=keep-id", "--label", "io.distrobridge.family=fedora",
        "--entrypoint", "/usr/bin/sleep", image, "infinity",
    ]
    created = _container(engine, *args, timeout=600)
    if created.returncode != 0:
        raise RuntimeError(created.stderr.strip() or "Could not create Fedora environment")
    try:
        _assert_fedora(engine, container_name)
    except (RuntimeError, OSError, subprocess.SubprocessError):
        _container(engine, "rm", "--force", container_name, timeout=60)
        raise
    return Environment(name, container_name, image, True, family="fedora")


def install_rpm(
    engine: ContainerEngine,
    container_name: str,
    package_path: str | Path,
    *,
    approved: bool = False,
) -> None:
    if not approved:
        raise PermissionError("Installing an RPM requires explicit approval")
    _validate_fedora_engine(engine)
    package = Path(package_path).expanduser().resolve(strict=True)
    if not package.is_file() or package.suffix.lower() != ".rpm":
        raise ValueError("Expected an existing .rpm file")
    _assert_fedora(engine, container_name)
    copied = _container(engine, "cp", str(package), f"{container_name}:/tmp/distrobridge-package.rpm")
    if copied.returncode != 0:
        raise RuntimeError(copied.stderr.strip() or "Could not copy RPM into Fedora environment")
    try:
        install = _container(
            engine, "exec", container_name, "dnf", "install", "--assumeyes",
            "--setopt=install_weak_deps=False", "/tmp/distrobridge-package.rpm", timeout=900,
        )
        if install.returncode != 0:
            detail = install.stderr.strip() or "DNF returned a non-zero exit status"
            raise RuntimeError(
                "RPM installation failed; the Fedora environment may contain partial "
                f"DNF changes. Inspect RPM/DNF state before retrying. {detail}"
            )
    finally:
        _container(
            engine, "exec", container_name, "rm", "-f",
            "/tmp/distrobridge-package.rpm", timeout=15,
        )


def rpm_package_executables(
    engine: ContainerEngine, container_name: str, package_name: str
) -> list[str]:
    _validate_fedora_engine(engine)
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9+_.-]*", package_name):
        raise ValueError("Invalid RPM package name")
    _assert_fedora(engine, container_name)
    result = _container(engine, "exec", container_name, "rpm", "-ql", package_name, timeout=30)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or "Could not list installed RPM files")
    candidates = [
        path for path in result.stdout.splitlines()
        if path.startswith(("/usr/bin/", "/usr/games/", "/opt/")) and not path.endswith("/")
    ]
    executable = []
    for path in candidates:
        check = _container(engine, "exec", container_name, "test", "-x", path, timeout=10)
        if check.returncode == 0:
            executable.append(path)
    return sorted(set(executable))


def run_fedora_application(
    engine: ContainerEngine,
    container_name: str,
    executable: str,
    args: Sequence[str] = (),
    *,
    working_directory: str | None = None,
    interactive: bool = False,
) -> int:
    _validate_fedora_engine(engine)
    _assert_fedora(engine, container_name)
    if (
        not executable.startswith(("/usr/bin/", "/usr/games/", "/opt/"))
        or ".." in Path(executable).parts
    ):
        raise ValueError("Application executable must be an absolute path inside an allowed application directory")
    command = ["exec"]
    if interactive:
        command.extend(["--interactive", "--tty"])
    command.extend(["--user", "65534:65534"])
    if working_directory is not None:
        if not working_directory.startswith("/") or ".." in Path(working_directory).parts:
            raise ValueError("Container working directory must be a safe absolute path")
        command.extend(["--workdir", working_directory])
    command.extend([container_name, "env", "HOME=/tmp", executable, *args])
    return subprocess.run([engine.command, *command], check=False, timeout=3600).returncode



def remove_fedora_environment(
    engine: ContainerEngine, name: str, *, approved: bool = False
) -> None:
    if not approved:
        raise PermissionError("Removing a Fedora environment requires explicit approval")
    _validate_fedora_engine(engine)
    container_name = environment_container_name(name)
    family = _inspect(
        engine, container_name,
        '{{index .Config.Labels "io.distrobridge.family"}}',
    )
    if family != "fedora":
        raise RuntimeError("Refusing to remove a container not marked as a DistroBridge Fedora environment")
    result = _container(engine, "rm", "--force", container_name, timeout=60)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or "Could not remove Fedora environment")


def validate_fedora_executable(
    engine: ContainerEngine,
    container_name: str,
    executable: str,
    working_directory: str | None = None,
) -> None:
    """Verify a Fedora application path exists and is executable, without running it."""
    _validate_fedora_engine(engine)
    if (
        not executable.startswith(("/usr/bin/", "/usr/games/", "/opt/"))
        or ".." in Path(executable).parts
    ):
        raise ValueError(
            "Application executable must be an absolute path inside an allowed application directory"
        )
    if working_directory is not None and (
        not working_directory.startswith("/")
        or ".." in Path(working_directory).parts
    ):
        raise ValueError("Fedora working directory must be a safe absolute path")
    _assert_fedora(engine, container_name)
    result = _container(engine, "exec", container_name, "test", "-x", executable, timeout=15)
    if result.returncode != 0:
        raise FileNotFoundError(
            f"Fedora executable is missing or not executable: {executable}"
        )
    if working_directory is not None:
        directory = _container(
            engine, "exec", container_name, "test", "-d", working_directory, timeout=15,
        )
        if directory.returncode != 0:
            raise FileNotFoundError(
                f"Fedora working directory does not exist: {working_directory}"
            )
