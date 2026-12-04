"""Rootless Podman Fedora userspace operations for RPM applications."""
from __future__ import annotations

import re
import subprocess
from collections.abc import Sequence
from pathlib import Path

from distrobridge.session import discover_host_session
from distrobridge.containers import (
    ContainerEngine,
    Environment,
    _container,
    _inspect,
    _validate_engine,
    _session_enabled,
    _session_metadata,
    _validate_forwarded_session,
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
    wayland: bool | None = None,
    pipewire: bool | None = None,
) -> Environment:
    if not approved:
        raise PermissionError("Creating a Fedora environment requires explicit approval")
    _validate_fedora_engine(engine)
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._:/-]{0,127}", image):
        raise ValueError("Invalid Fedora image reference")

    container_name = environment_container_name(name)
    requested_wayland = bool(wayland)
    requested_pipewire = bool(pipewire)
    session = None
    if requested_wayland or requested_pipewire:
        session = discover_host_session(
            wayland=requested_wayland, pipewire=requested_pipewire,
        )

    running = _inspect(engine, container_name, "{{.State.Running}}")
    if running is not None:
        if running.lower() != "true":
            started = _container(engine, "start", container_name)
            if started.returncode != 0:
                raise RuntimeError(started.stderr.strip() or "Could not start Fedora environment")
        existing_image = _inspect(engine, container_name, "{{.Config.Image}}") or image
        metadata = _session_metadata(engine, container_name)
        if wayland is not None and requested_wayland != _session_enabled(metadata, "wayland"):
            raise RuntimeError(
                "Existing Fedora environment has different Wayland forwarding settings; "
                "remove and recreate it"
            )
        if pipewire is not None and requested_pipewire != _session_enabled(metadata, "pipewire"):
            raise RuntimeError(
                "Existing Fedora environment has different PipeWire forwarding settings; "
                "remove and recreate it"
            )
        _assert_fedora(engine, container_name)
        if _session_enabled(metadata, "wayland") or _session_enabled(metadata, "pipewire"):
            _validate_forwarded_session(engine, container_name, metadata)
        return Environment(
            name, container_name, existing_image, True,
            _session_enabled(metadata, "wayland"),
            _session_enabled(metadata, "pipewire"),
            "fedora",
        )

    args = [
        "run", "--detach", "--name", container_name, "--hostname", container_name,
        "--pull=missing", "--security-opt=no-new-privileges", "--cap-drop=ALL",
        "--cap-add=CHOWN,DAC_OVERRIDE,FOWNER,FSETID,SETGID,SETUID",
        "--pids-limit=256", "--memory=2g", "--memory-swap=2g", "--cpus=2",
        "--init", "--ipc=private", "--uts=private", "--network=slirp4netns",
        "--label", "io.distrobridge.family=fedora",
        "--label", f"io.distrobridge.session.wayland={str(requested_wayland).lower()}",
        "--label", f"io.distrobridge.session.pipewire={str(requested_pipewire).lower()}",
    ]
    if session is None:
        args.append("--userns=keep-id")
    else:
        runtime_target = "/run/user/65534"
        args.extend([
            "--userns=keep-id:uid=65534,gid=65534",
            "--tmpfs",
            f"{runtime_target}:rw,noexec,nosuid,nodev,size=1m,mode=0700",
            "--label", f"io.distrobridge.session.uid={session.uid}",
            "--label", f"io.distrobridge.session.gid={session.gid}",
            "--label", f"io.distrobridge.session.runtime_dir={session.runtime_dir}",
            "--label", f"io.distrobridge.session.wayland_display={session.wayland_display or ''}",
        ])
        if session.wayland_socket:
            args.extend([
                "--mount",
                f"type=glob,src={session.wayland_socket},destination={runtime_target}",
            ])
        if session.pipewire_socket:
            args.extend([
                "--mount",
                f"type=glob,src={session.pipewire_socket},destination={runtime_target}",
            ])
    args.extend(["--entrypoint", "/usr/bin/sleep", image, "infinity"])

    created = _container(engine, *args, timeout=600)
    if created.returncode != 0:
        raise RuntimeError(created.stderr.strip() or "Could not create Fedora environment")
    try:
        _assert_fedora(engine, container_name)
        if session is not None:
            owned = _container(
                engine, "exec", container_name, "chown", "65534:65534",
                "/run/user/65534", timeout=20,
            )
            if owned.returncode != 0:
                raise RuntimeError(
                    owned.stderr.strip()
                    or "Could not prepare private Fedora session runtime directory"
                )
            metadata = _session_metadata(engine, container_name)
            expected = {
                "wayland": str(requested_wayland).lower(),
                "pipewire": str(requested_pipewire).lower(),
                "uid": str(session.uid),
                "gid": str(session.gid),
                "runtime_dir": str(session.runtime_dir),
                "wayland_display": session.wayland_display or "",
            }
            if any(metadata.get(key) != value for key, value in expected.items()):
                raise RuntimeError("Fedora session forwarding metadata was not stored correctly")
            _validate_forwarded_session(engine, container_name, metadata)
    except (RuntimeError, ValueError, PermissionError, OSError, subprocess.SubprocessError):
        _container(engine, "rm", "--force", container_name, timeout=60)
        raise
    return Environment(
        name, container_name, image, True,
        requested_wayland, requested_pipewire, "fedora",
    )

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
        raise ValueError(
            "Application executable must be an absolute path inside an allowed application directory"
        )
    if working_directory is not None and (
        not working_directory.startswith("/")
        or ".." in Path(working_directory).parts
    ):
        raise ValueError("Container working directory must be a safe absolute path")

    metadata = _session_metadata(engine, container_name)
    uid, gid, runtime_target, _ = _validate_forwarded_session(
        engine, container_name, metadata,
    )
    command = ["exec"]
    if interactive:
        command.extend(["--interactive", "--tty"])
    command.extend(["--user", f"{uid}:{gid}"])
    if working_directory is not None:
        command.extend(["--workdir", working_directory])
    environment = ["HOME=/tmp"]
    if runtime_target:
        environment.append(f"XDG_RUNTIME_DIR={runtime_target}")
        if _session_enabled(metadata, "wayland"):
            environment.append(f"WAYLAND_DISPLAY={metadata['wayland_display']}")
        if _session_enabled(metadata, "pipewire"):
            environment.append("PIPEWIRE_REMOTE=pipewire-0")
    command.extend([container_name, "env", *environment, executable, *args])
    return subprocess.run(
        [engine.command, *command], check=False, timeout=3600,
    ).returncode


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
