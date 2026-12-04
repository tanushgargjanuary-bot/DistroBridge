"""Rootless container discovery and tightly-scoped Debian environment operations."""
from __future__ import annotations

import hashlib
import re
import shutil
import subprocess
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path

from distrobridge.session import discover_host_session


@dataclass(frozen=True)
class ContainerEngine:
    command: str
    kind: str
    version: str
    rootless: bool


@dataclass(frozen=True)
class Environment:
    name: str
    container_name: str
    image: str
    running: bool
    wayland: bool = False
    pipewire: bool = False
    family: str = "debian"


def _run(command: Sequence[str], timeout: int = 30) -> subprocess.CompletedProcess[str]:
    return subprocess.run(list(command), capture_output=True, text=True, timeout=timeout, check=False)


def detect_container_engine() -> ContainerEngine | None:
    podman = shutil.which("podman")
    if podman:
        try:
            rootless = _run(
                [podman, "info", "--format", "{{.Host.Security.Rootless}}"], timeout=12
            )
            version = _run([podman, "version", "--format", "{{.Client.Version}}"], timeout=12)
            if (
                rootless.returncode == 0
                and rootless.stdout.strip().lower() == "true"
                and version.returncode == 0
            ):
                return ContainerEngine(podman, "podman", version.stdout.strip(), True)
        except (OSError, subprocess.TimeoutExpired):
            pass

    docker = shutil.which("docker")
    if docker:
        try:
            security = _run([docker, "info", "--format", "{{json .SecurityOptions}}"], timeout=12)
            version = _run([docker, "version", "--format", "{{.Client.Version}}"], timeout=12)
            if (
                security.returncode == 0
                and "rootless" in security.stdout.lower()
                and version.returncode == 0
            ):
                return ContainerEngine(docker, "docker", version.stdout.strip(), True)
        except (OSError, subprocess.TimeoutExpired):
            pass

    return None


def environment_container_name(name: str) -> str:
    slug = re.sub(r"[^a-z0-9-]+", "-", name.lower()).strip("-")[:32]
    if not slug:
        raise ValueError("Environment name must contain letters or numbers")
    digest = hashlib.sha256(name.encode("utf-8")).hexdigest()[:8]
    return f"distrobridge-{slug}-{digest}"


def _validate_engine(engine: ContainerEngine) -> None:
    if not engine.rootless:
        raise PermissionError("DistroBridge refuses operations through a rootful container engine")
    if engine.kind not in {"podman", "docker"}:
        raise ValueError("Unsupported container engine")


def _container(
    engine: ContainerEngine, *args: str, timeout: int = 60
) -> subprocess.CompletedProcess[str]:
    _validate_engine(engine)
    return _run([engine.command, *args], timeout)


def _inspect(engine: ContainerEngine, container_name: str, template: str) -> str | None:
    result = _container(engine, "inspect", "--format", template, container_name, timeout=15)
    return result.stdout.strip() if result.returncode == 0 else None


def _assert_debian(engine: ContainerEngine, container_name: str) -> None:
    family = _inspect(engine, container_name, '{{index .Config.Labels "io.distrobridge.family"}}')
    if family not in (None, "", "debian"):
        raise RuntimeError("Selected environment is not a DistroBridge Debian environment")
    result = _container(engine, "exec", container_name, "cat", "/etc/os-release", timeout=15)
    if result.returncode != 0 or not re.search(r"(?m)^ID=debian$", result.stdout):
        raise RuntimeError("Selected environment is not a Debian userspace; refusing package operations")


def _session_metadata(engine: ContainerEngine, container_name: str) -> dict[str, str | None]:
    keys = ("wayland", "pipewire", "uid", "gid", "runtime_dir", "wayland_display")
    return {
        key: _inspect(
            engine, container_name,
            '{{index .Config.Labels "io.distrobridge.session.' + key + '"}}',
        )
        for key in keys
    }


def _session_enabled(metadata: dict[str, str | None], key: str) -> bool:
    return metadata.get(key) == "true"


def _validate_forwarded_session(
    engine: ContainerEngine, container_name: str,
    metadata: dict[str, str | None],
) -> tuple[int, int, str, list[tuple[Path, str]]]:
    wayland = _session_enabled(metadata, "wayland")
    pipewire = _session_enabled(metadata, "pipewire")
    if not (wayland or pipewire):
        return 65534, 65534, "", []
    if engine.kind != "podman":
        raise PermissionError("Wayland/PipeWire forwarding currently requires rootless Podman")
    try:
        uid = int(metadata.get("uid") or "")
        gid = int(metadata.get("gid") or "")
    except ValueError as exc:
        raise RuntimeError("Container session metadata is incomplete; recreate the environment") from exc
    runtime_dir = metadata.get("runtime_dir")
    if not runtime_dir:
        raise RuntimeError("Container session metadata is incomplete; recreate the environment")
    session = discover_host_session(wayland=wayland, pipewire=pipewire)
    if (session.uid, session.gid, str(session.runtime_dir)) != (uid, gid, runtime_dir):
        raise RuntimeError(
            "The active host session differs from the session mounted into this environment. "
            "Recreate the environment from the current desktop session."
        )
    display = metadata.get("wayland_display")
    if wayland and display != session.wayland_display:
        raise RuntimeError("WAYLAND_DISPLAY changed; recreate the environment")
    runtime_target = "/run/user/65534"
    mounted: list[tuple[Path, str]] = []
    if wayland and session.wayland_socket:
        mounted.append((session.wayland_socket, f"{runtime_target}/{session.wayland_display}"))
    if pipewire and session.pipewire_socket:
        mounted.append((session.pipewire_socket, f"{runtime_target}/pipewire-0"))
    for host_socket, container_socket in mounted:
        result = _container(
            engine, "exec", container_name, "stat", "-c", "%i", container_socket,
            timeout=15,
        )
        try:
            host_inode = host_socket.stat().st_ino
        except OSError as exc:
            raise RuntimeError("A forwarded host session socket disappeared; recreate the environment") from exc
        if result.returncode != 0 or result.stdout.strip() != str(host_inode):
            raise RuntimeError(
                "A forwarded session socket is stale or unavailable inside the container. "
                "Remove and recreate the environment from the current desktop session."
            )
    return 65534, 65534, runtime_target, mounted


def create_environment(
    engine: ContainerEngine,
    name: str,
    image: str = "docker.io/library/debian:stable-slim",
    *,
    approved: bool = False,
    wayland: bool | None = None,
    pipewire: bool | None = None,
    network: str = "bridge",
) -> Environment:
    if network not in {"bridge", "none"}:
        raise ValueError("Managed environments support only bridge or none networking")
    if not approved:
        raise PermissionError("Creating a Debian environment requires explicit approval")
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._:/-]{0,127}", image):
        raise ValueError("Invalid container image reference")

    container_name = environment_container_name(name)
    requested_wayland = bool(wayland)
    requested_pipewire = bool(pipewire)
    if requested_wayland or requested_pipewire:
        if engine.kind != "podman":
            raise PermissionError("Wayland/PipeWire forwarding currently requires rootless Podman")
        session = discover_host_session(wayland=requested_wayland, pipewire=requested_pipewire)
    else:
        session = None
    running = _inspect(engine, container_name, "{{.State.Running}}")
    if running is not None:
        if running.lower() != "true":
            started = _container(engine, "start", container_name)
            if started.returncode != 0:
                raise RuntimeError(started.stderr.strip() or "Could not start existing environment")
        existing_image = _inspect(engine, container_name, "{{.Config.Image}}") or image
        metadata = _session_metadata(engine, container_name)
        if wayland is not None and requested_wayland != _session_enabled(metadata, "wayland"):
            raise RuntimeError("Existing environment has different Wayland forwarding settings; remove and recreate it")
        if pipewire is not None and requested_pipewire != _session_enabled(metadata, "pipewire"):
            raise RuntimeError("Existing environment has different PipeWire forwarding settings; remove and recreate it")
        _assert_debian(engine, container_name)
        return Environment(
            name, container_name, existing_image, True,
            _session_enabled(metadata, "wayland"), _session_enabled(metadata, "pipewire"),
        )

    args = [
        "run", "--detach", "--name", container_name, "--hostname", container_name,
        "--pull=missing", "--security-opt=no-new-privileges", "--cap-drop=ALL",
        "--cap-add=CHOWN,DAC_OVERRIDE,FOWNER,FSETID,SETGID,SETUID",
        "--pids-limit=256", "--memory=2g", "--memory-swap=2g", "--cpus=2",
        "--init", "--ipc=private", "--uts=private", f"--network={network}",
        "--label", "io.distrobridge.family=debian",
    ]
    if engine.kind == "podman":
        if session is None:
            args.append("--userns=keep-id")
        else:
            args.append("--userns=keep-id:uid=65534,gid=65534")
    if session is not None:
        runtime_target = "/run/user/65534"
        args.extend([
            "--tmpfs",
            f"{runtime_target}:rw,noexec,nosuid,nodev,size=1m,mode=0700",
            "--label", f"io.distrobridge.session.wayland={str(requested_wayland).lower()}",
            "--label", f"io.distrobridge.session.pipewire={str(requested_pipewire).lower()}",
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
    else:
        args.extend([
            "--label", "io.distrobridge.session.wayland=false",
            "--label", "io.distrobridge.session.pipewire=false",
        ])
    args.extend(["--entrypoint", "sleep", image, "infinity"])

    result = _container(engine, *args, timeout=300)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or "Container creation failed")
    try:
        _assert_debian(engine, container_name)
        if session is not None:
            owned = _container(
                engine, "exec", container_name, "chown", "65534:65534", "/run/user/65534",
                timeout=20,
            )
            if owned.returncode != 0:
                raise RuntimeError(owned.stderr.strip() or "Could not prepare private session runtime directory")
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
                raise RuntimeError("Container session forwarding metadata was not stored correctly")
            _validate_forwarded_session(engine, container_name, metadata)
    except (RuntimeError, ValueError, PermissionError, OSError, subprocess.SubprocessError):
        _container(engine, "rm", "--force", container_name, timeout=60)
        raise
    return Environment(name, container_name, image, True, requested_wayland, requested_pipewire)


def list_environments(engine: ContainerEngine) -> list[Environment]:
    result = _container(engine, "ps", "--all", "--format", "{{.Names}}")
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or "Could not list containers")

    values = []
    for name in result.stdout.splitlines():
        if not re.fullmatch(r"distrobridge-[a-z0-9-]+-[0-9a-f]{8}", name):
            continue
        image = _inspect(engine, name, "{{.Config.Image}}") or "unknown"
        running = (_inspect(engine, name, "{{.State.Running}}") or "").lower() == "true"
        metadata = _session_metadata(engine, name)
        family = _inspect(
            engine, name, '{{index .Config.Labels "io.distrobridge.family"}}',
        ) or "debian"
        values.append(Environment(
            name, name, image, running,
            _session_enabled(metadata, "wayland"), _session_enabled(metadata, "pipewire"),
            family,
        ))
    return values


def remove_environment(engine: ContainerEngine, name: str, *, approved: bool = False) -> None:
    if not approved:
        raise PermissionError("Removing a Debian environment requires explicit approval")
    container_name = environment_container_name(name)
    family = _inspect(engine, container_name, '{{index .Config.Labels "io.distrobridge.family"}}')
    if family == "fedora":
        raise RuntimeError("This is a Fedora environment; use 'distrobridge fedora remove'.")
    result = _container(engine, "rm", "--force", container_name, timeout=60)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or "Could not remove environment")


def install_deb(
    engine: ContainerEngine,
    container_name: str,
    package_path: str | Path,
    *,
    approved: bool = False,
) -> None:
    if not approved:
        raise PermissionError("Installing a package requires explicit approval")

    package = Path(package_path).expanduser().resolve(strict=True)
    if not package.is_file() or package.suffix.lower() != ".deb":
        raise ValueError("Expected an existing .deb file")

    _assert_debian(engine, container_name)
    copied = _container(engine, "cp", str(package), f"{container_name}:/tmp/distrobridge-package.deb")
    if copied.returncode != 0:
        raise RuntimeError(copied.stderr.strip() or "Could not copy package into Debian environment")

    try:
        update = _container(engine, "exec", container_name, "apt-get", "update", timeout=600)
        if update.returncode != 0:
            raise RuntimeError(update.stderr.strip() or "APT index update failed inside container")

        install = _container(
            engine, "exec", container_name, "apt-get", "install", "-y",
            "--no-install-recommends", "/tmp/distrobridge-package.deb", timeout=900,
        )
        if install.returncode != 0:
            detail = install.stderr.strip() or "APT returned a non-zero exit status"
            raise RuntimeError(
                "Package installation failed; the Debian environment may contain partial "
                f"package-manager changes. Inspect dpkg state before retrying. {detail}"
            )
    finally:
        _container(
            engine, "exec", container_name, "rm", "-f",
            "/tmp/distrobridge-package.deb", timeout=15,
        )


def package_executables(
    engine: ContainerEngine, container_name: str, package_name: str
) -> list[str]:
    if not re.fullmatch(r"[a-z0-9][a-z0-9+.-]*", package_name):
        raise ValueError("Invalid Debian package name")

    result = _container(engine, "exec", container_name, "dpkg-query", "-L", package_name, timeout=30)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or "Could not list installed package files")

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


def run_application(
    engine: ContainerEngine,
    container_name: str,
    executable: str,
    args: Sequence[str] = (),
    *,
    working_directory: str | None = None,
    interactive: bool = False,
) -> int:
    _validate_engine(engine)
    if (
        not executable.startswith(("/usr/bin/", "/usr/games/", "/opt/"))
        or ".." in Path(executable).parts
    ):
        raise ValueError("Application executable must be an absolute path inside an allowed application directory")
    if working_directory is not None and (
        not working_directory.startswith("/") or ".." in Path(working_directory).parts
    ):
        raise ValueError("Container working directory must be a safe absolute path")
    command = ["exec"]
    if interactive:
        command.extend(["--interactive", "--tty"])
    metadata = _session_metadata(engine, container_name)
    uid, gid, runtime_target, _ = _validate_forwarded_session(engine, container_name, metadata)
    command.extend(["--user", f"{uid}:{gid}"])
    if working_directory is not None:
        command.extend(["--workdir", working_directory])
    _assert_debian(engine, container_name)
    environment = ["HOME=/tmp"]
    if runtime_target:
        environment.append(f"XDG_RUNTIME_DIR={runtime_target}")
        if _session_enabled(metadata, "wayland"):
            environment.append(f"WAYLAND_DISPLAY={metadata['wayland_display']}")
        if _session_enabled(metadata, "pipewire"):
            environment.append("PIPEWIRE_REMOTE=pipewire-0")
    command.extend([container_name, "env", *environment, executable, *args])
    # Stream application output directly. Capturing arbitrary app output can consume
    # unbounded memory and may retain secrets in diagnostic buffers.
    return subprocess.run(
        [engine.command, *command], check=False, timeout=3600
    ).returncode


def engine_dict(engine: ContainerEngine) -> dict[str, object]:
    return asdict(engine)


def environment_dict(environment: Environment) -> dict[str, object]:
    return asdict(environment)
