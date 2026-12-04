"""Dependency-free DistroBridge command-line interface."""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path

from distrobridge import __version__
from distrobridge.app_diagnostics import (
    diagnose_application,
    diagnose_registry,
    finding_dict,
    repair_plan,
)
from distrobridge.apps import (
    install_app_desktop,
    launch_application,
    list_applications,
    register_container,
    register_native,
    remove_app_desktop,
    remove_application,
)
from distrobridge.backends import select_backend
from distrobridge.compatibility import analyze_debian_package, analyze_rpm_architecture, report_dict
from distrobridge.containers import (
    create_environment,
    detect_container_engine,
    environment_container_name,
    install_deb,
    list_environments,
    package_executables,
    remove_environment,
    run_application,
)
from distrobridge.debian import inspect_deb, package_dict
from distrobridge.dependency_resolution import (
    MAPPING_VERSION,
    analyze_debian_dependencies,
    analyze_elf_strategy,
    collect_host_inventory,
    strategy_dict,
)
from distrobridge.detection import detect_file
from distrobridge.engine import execute_plan, plan_execution
from distrobridge.fedora import (
    DEFAULT_FEDORA_IMAGE,
    create_fedora_environment,
    install_rpm,
    remove_fedora_environment,
    rpm_package_executables,
    run_fedora_application,
)
from distrobridge.inspection import as_dict, inspect_elf, inspect_jar
from distrobridge.registry import get_application
from distrobridge.rpm import inspect_rpm
from distrobridge.rpm import package_dict as rpm_package_dict
from distrobridge.runtimes import discover_java, runtime_dict
from distrobridge.system import host_info, read_os_release


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="distrobridge",
        description="Inspect and run Linux applications across distributions.",
    )
    parser.add_argument("--version", action="version", version=f"DistroBridge {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("info", help="Show host information")
    doctor = sub.add_parser("doctor", help="Check optional host tools and runtimes")
    doctor.add_argument("--json", action="store_true", help="Emit machine-readable diagnostics")

    detect = sub.add_parser("detect", help="Identify an application without executing it")
    detect.add_argument("path", type=Path)

    inspect = sub.add_parser("inspect", help="Inspect application metadata without executing it")
    inspect.add_argument("path", type=Path)

    compatibility = sub.add_parser("compatibility", help="Analyze dependency evidence and execution strategy")
    compatibility.add_argument("path", type=Path)

    java = sub.add_parser("runtimes", help="List installed Java runtimes")
    java.add_argument("--json", action="store_true")

    run = sub.add_parser("run", help="Run a native app or an installed app in a Debian environment")
    run.add_argument("path", type=Path, nargs="?")
    run.add_argument("--environment", help="Run inside a named DistroBridge environment")
    run.add_argument("--command", dest="executable", help="Executable path inside the Debian environment")
    run.add_argument("app_args", nargs=argparse.REMAINDER, help="Arguments passed to the application")

    install = sub.add_parser("install", help="Install a Debian package inside an isolated environment")
    install.add_argument("path", type=Path)
    install.add_argument("--environment", default="debian-stable")
    install.add_argument("--image", default="docker.io/library/debian:stable-slim")
    install.add_argument("--yes", action="store_true", help="Approve container creation and package installation")

    fedora = sub.add_parser("fedora", help="Manage isolated Fedora RPM environments")
    fedora_sub = fedora.add_subparsers(dest="fedora_action", required=True)
    fedora_create = fedora_sub.add_parser("create", help="Create a rootless Fedora environment")
    fedora_create.add_argument("name")
    fedora_create.add_argument("--image", default=DEFAULT_FEDORA_IMAGE)
    fedora_create.add_argument("--wayland", action="store_true", default=None, help="Explicitly forward the current Wayland socket")
    fedora_create.add_argument("--pipewire", action="store_true", default=None, help="Explicitly forward the current PipeWire socket")
    fedora_create.add_argument("--yes", action="store_true")
    fedora_install = fedora_sub.add_parser("install", help="Install an RPM inside Fedora")
    fedora_install.add_argument("path", type=Path)
    fedora_install.add_argument("--environment", default="fedora-rpm")
    fedora_install.add_argument("--image", default=DEFAULT_FEDORA_IMAGE)
    fedora_install.add_argument("--wayland", action="store_true", default=None, help="Explicitly forward the current Wayland socket")
    fedora_install.add_argument("--pipewire", action="store_true", default=None, help="Explicitly forward the current PipeWire socket")
    fedora_install.add_argument("--yes", action="store_true")
    fedora_run = fedora_sub.add_parser("run", help="Run an app inside a Fedora environment")
    fedora_run.add_argument("--environment", required=True)
    fedora_run.add_argument("--command", dest="executable", required=True)
    fedora_run.add_argument("app_args", nargs=argparse.REMAINDER)
    fedora_remove = fedora_sub.add_parser("remove", help="Delete a Fedora environment and its packages")
    fedora_remove.add_argument("name")
    fedora_remove.add_argument("--yes", action="store_true")

    apps = sub.add_parser("apps", help="Manage registered applications and desktop launchers")
    apps_sub = apps.add_subparsers(dest="apps_action", required=True)
    apps_sub.add_parser("list", help="List registered applications")
    app_diagnose = apps_sub.add_parser("diagnose", help="Diagnose one application or the full registry")
    app_diagnose.add_argument("app_id", nargs="?")
    app_diagnose.add_argument("--json", action="store_true", help="Emit JSON findings")
    app_plan = apps_sub.add_parser("repair-plan", help="Show safe, non-mutating repair actions")
    app_plan.add_argument("app_id", nargs="?")
    app_repair = apps_sub.add_parser("repair", help="Apply supported safe repairs after approval")
    app_repair.add_argument("app_id")
    app_repair.add_argument("--yes", action="store_true", help="Approve desktop entry regeneration")

    app_show = apps_sub.add_parser("show", help="Show a registered application")
    app_show.add_argument("app_id")

    app_register = apps_sub.add_parser("register", help="Register a native or container application")
    app_register.add_argument("--id", dest="app_id", required=True)
    app_register.add_argument("--name", required=True)
    app_register.add_argument("--backend", choices=("native", "container"), default="native")
    app_register.add_argument("--path", help="Native ELF, AppImage or JAR artifact")
    app_register.add_argument("--environment", help="Existing DistroBridge Debian or Fedora environment")
    app_register.add_argument("--family", choices=("debian", "fedora"), help="Assert the detected environment family")
    app_register.add_argument("--executable", help="Executable path inside the container")
    app_register.add_argument("--arg", dest="app_args", action="append", default=[])
    app_register.add_argument("--working-directory")
    app_register.add_argument("--icon", help="Optional local PNG or safe SVG icon")
    app_register.add_argument("--terminal", action="store_true")
    app_register.add_argument("--yes", action="store_true", help="Approve registry modification")

    app_launch = apps_sub.add_parser("launch", help="Launch a registered application")
    app_launch.add_argument("app_id")
    app_launch.add_argument("app_args", nargs=argparse.REMAINDER)

    app_remove = apps_sub.add_parser("remove", help="Remove registry entry and DistroBridge desktop assets")
    app_remove.add_argument("app_id")
    app_remove.add_argument("--yes", action="store_true")

    desktop_install = apps_sub.add_parser("desktop-install", help="Create a desktop launcher")
    desktop_install.add_argument("app_id")
    desktop_install.add_argument("--icon")
    desktop_install.add_argument("--yes", action="store_true")

    desktop_remove = apps_sub.add_parser("desktop-remove", help="Remove a DistroBridge desktop launcher")
    desktop_remove.add_argument("app_id")
    desktop_remove.add_argument("--yes", action="store_true")

    sub.add_parser("environments", help="List DistroBridge-managed containers")

    env = sub.add_parser("environment", help="Manage isolated Debian environments")
    env_sub = env.add_subparsers(dest="environment_action", required=True)

    create = env_sub.add_parser("create", help="Create or start a Debian environment")
    create.add_argument("name")
    create.add_argument("--image", default="docker.io/library/debian:stable-slim")
    create.add_argument("--wayland", action="store_true", default=None, help="Explicitly forward the current Wayland socket (rootless Podman only)")
    create.add_argument("--pipewire", action="store_true", default=None, help="Explicitly forward the current PipeWire socket (rootless Podman only)")
    create.add_argument("--yes", action="store_true")

    remove = env_sub.add_parser("remove", help="Remove an environment and its installed packages")
    remove.add_argument("name")
    remove.add_argument("--yes", action="store_true")

    return parser


def _approve(message: str, yes: bool) -> bool:
    if yes:
        return True
    if not sys.stdin.isatty():
        print(
            "Approval required. Re-run with --yes to explicitly approve this operation.",
            file=sys.stderr,
        )
        return False
    return input(f"{message} [y/N] ").strip().lower() in {"y", "yes"}


def _container_engine():
    engine = detect_container_engine()
    if engine is None:
        raise RuntimeError(
            "No supported rootless container engine found. Configure rootless Podman "
            "(preferred) or rootless Docker. Rootful daemons are not accepted."
        )
    return engine


def _run_debian(args: argparse.Namespace) -> int:
    if not args.environment or not args.executable:
        raise ValueError("Debian execution requires both --environment and --command")
    app_args = args.app_args[1:] if args.app_args[:1] == ["--"] else args.app_args
    return run_application(
        _container_engine(),
        environment_container_name(args.environment),
        args.executable,
        app_args,
    )


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.command == "info":
            print(json.dumps(host_info(), indent=2))

        elif args.command == "doctor":
            if args.json:
                print(json.dumps({
                    "host": host_info(),
                    "findings": [finding_dict(item) for item in diagnose_registry()],
                }, indent=2))
            else:
                for name in ("java", "readelf", "pacman", "apt-get", "dnf", "rpm", "podman", "docker", "distrobox"):
                    print(f"{name:12} {shutil.which(name) or 'not found'}")
                engine = detect_container_engine()
                detail = f"{engine.kind} {engine.version}" if engine else "not available"
                print(f"{'rootless engine':16} {detail}")

        elif args.command == "detect":
            print(json.dumps(asdict(detect_file(args.path)), indent=2))

        elif args.command == "inspect":
            detection = detect_file(args.path)
            if detection.format == "deb":
                data = package_dict(inspect_deb(args.path))
            elif detection.format == "rpm":
                data = rpm_package_dict(inspect_rpm(args.path))
            elif detection.format == "jar":
                data = as_dict(inspect_jar(args.path))
            elif detection.format in {"elf", "appimage"}:
                data = as_dict(inspect_elf(args.path))
            else:
                data = {"format": detection.format, "details": detection.details}
            print(json.dumps(data, indent=2))

        elif args.command == "compatibility":
            detection = detect_file(args.path)
            inventory = collect_host_inventory(os_release=read_os_release())
            if detection.format == "deb":
                package = inspect_deb(args.path)
                strategy = analyze_debian_dependencies(package, inventory)
                result = {
                    "backend": asdict(select_backend(args.path)),
                    "compatibility": report_dict(analyze_debian_package(package)),
                    "strategy": strategy_dict(strategy),
                    "mapping_version": MAPPING_VERSION,
                    "package": package_dict(package),
                }
            elif detection.format == "rpm":
                package = inspect_rpm(args.path)
                result = {
                    "backend": asdict(select_backend(args.path)),
                    "compatibility": analyze_rpm_architecture(package),
                    "package": rpm_package_dict(package),
                }
            elif detection.format in {"elf", "appimage"}:
                result = {
                    "strategy": strategy_dict(analyze_elf_strategy(args.path)),
                    "mapping_version": MAPPING_VERSION,
                    "host_inventory": {
                        "distribution": inventory.distribution,
                        "architecture": inventory.architecture,
                        "package_manager": inventory.package_manager,
                        "inventory_complete": inventory.inventory_complete,
                        "warnings": inventory.warnings,
                    },
                }
            else:
                raise ValueError(
                    f"Compatibility analysis is not supported for {detection.format!r}"
                )
            print(json.dumps(result, indent=2))

        elif args.command == "runtimes":
            values = [runtime_dict(item) for item in discover_java()]
            if args.json:
                print(json.dumps(values, indent=2))
            else:
                lines = [
                    f"Java {value['version'] or 'unknown'}: {value['executable']}"
                    for value in values
                ]
                print("\n".join(lines) if lines else "No Java runtime found")

        elif args.command == "apps":
            if args.apps_action == "list":
                print(json.dumps(list_applications(), indent=2))
            elif args.apps_action in {"diagnose", "repair-plan"}:
                findings = (
                    diagnose_application(get_application(args.app_id))
                    if args.app_id else diagnose_registry()
                )
                payload = [finding_dict(item) for item in findings]
                if args.apps_action == "diagnose":
                    print(json.dumps(payload, indent=2))
                else:
                    print(json.dumps({
                        "findings": payload,
                        "repair_plan": repair_plan(findings),
                    }, indent=2))
            elif args.apps_action == "repair":
                app = get_application(args.app_id)
                findings = diagnose_application(app)
                candidates = [
                    item for item in findings
                    if item.code in {"DESKTOP_ENTRY_MISSING", "DESKTOP_ENTRY_NOT_INSTALLED"}
                ]
                if not candidates:
                    print("No supported safe repair is available.")
                    return 0
                if (
                    app.backend != "native" or not app.artifact_path
                    or not Path(app.artifact_path).is_file()
                ):
                    print(
                        "Repair blocked: application payload must exist and use the native backend.",
                        file=sys.stderr,
                    )
                    return 2
                if not _approve(
                    f"Regenerate the DistroBridge desktop entry for {args.app_id!r}?",
                    args.yes,
                ):
                    return 1
                repaired = install_app_desktop(args.app_id)
                if not repaired.desktop_entry or not Path(repaired.desktop_entry).is_file():
                    raise RuntimeError("Desktop entry repair did not verify successfully")
                print(json.dumps({
                    "repaired": True, "desktop_entry": repaired.desktop_entry,
                }, indent=2))
            elif args.apps_action == "show":
                print(json.dumps(asdict(get_application(args.app_id)), indent=2))
            elif args.apps_action == "register":
                message = f"Register {args.name!r} as {args.app_id!r} in the persistent DistroBridge application registry?"
                if not _approve(message, args.yes):
                    return 1
                if args.backend == "native":
                    if args.family is not None:
                        raise ValueError("--family applies only to container applications")
                    if not args.path:
                        raise ValueError("Native registration requires --path")
                    app = register_native(
                        args.app_id, args.name, args.path,
                        arguments=args.app_args,
                        working_directory=args.working_directory,
                        icon_path=args.icon,
                        terminal=args.terminal,
                    )
                else:
                    if not args.environment or not args.executable:
                        raise ValueError("Container registration requires --environment and --executable")
                    app = register_container(
                        args.app_id, args.name, args.environment, args.executable,
                        arguments=args.app_args,
                        working_directory=args.working_directory,
                        icon_path=args.icon,
                        terminal=args.terminal,
                        environment_family=args.family,
                    )
                print(json.dumps(asdict(app), indent=2))
            elif args.apps_action == "launch":
                app_args = args.app_args[1:] if args.app_args[:1] == ["--"] else args.app_args
                return launch_application(args.app_id, app_args)
            elif args.apps_action == "desktop-install":
                message = f"Create a DistroBridge launcher for {args.app_id!r} in the user's applications menu?"
                if not _approve(message, args.yes):
                    return 1
                app = install_app_desktop(args.app_id, args.icon)
                print(json.dumps(asdict(app), indent=2))
            elif args.apps_action == "desktop-remove":
                message = f"Remove DistroBridge's desktop entry, launcher wrapper and managed icon for {args.app_id!r}?"
                if not _approve(message, args.yes):
                    return 1
                app = remove_app_desktop(args.app_id)
                print(json.dumps(asdict(app), indent=2))
            elif args.apps_action == "remove":
                message = f"Remove registry entry and DistroBridge-managed desktop assets for {args.app_id!r}? The application payload and container will be preserved."
                if not _approve(message, args.yes):
                    return 1
                remove_application(args.app_id)
                print(f"Removed application registration: {args.app_id}")

        elif args.command == "environments":
            environments = list_environments(_container_engine())
            print(json.dumps([asdict(item) for item in environments], indent=2))

        elif args.command == "fedora":
            engine = _container_engine()
            if args.fedora_action == "create":
                requested_session = []
                if args.wayland:
                    requested_session.append("Wayland display socket")
                if args.pipewire:
                    requested_session.append("PipeWire audio socket")
                session_text = (
                    " It will expose only these explicitly requested host sockets: "
                    + ", ".join(requested_session) + "."
                    if requested_session else ""
                )
                if not _approve(
                    f"Create/start Fedora environment {args.name!r} using {args.image!r}? "
                    "This uses rootless Podman and may download an image." + session_text,
                    args.yes,
                ):
                    return 1
                result = create_fedora_environment(
                    engine, args.name, args.image, approved=True,
                    wayland=args.wayland, pipewire=args.pipewire,
                )
                print(json.dumps(asdict(result), indent=2))
            elif args.fedora_action == "install":
                package = inspect_rpm(args.path)
                compatibility = analyze_rpm_architecture(package)
                if not compatibility["architecture_compatible"]:
                    raise RuntimeError("RPM architecture is incompatible with the host; refusing installation.")
                requested_session = []
                if args.wayland:
                    requested_session.append("Wayland display socket")
                if args.pipewire:
                    requested_session.append("PipeWire audio socket")
                session_text = (
                    " It will expose only these explicitly requested host sockets: "
                    + ", ".join(requested_session) + "."
                    if requested_session else ""
                )
                if not _approve(
                    f"Create/start Fedora environment {args.environment!r}, pull {args.image!r} "
                    f"if missing, and install {package.name}-{package.version}-{package.release} "
                    "inside it?" + session_text,
                    args.yes,
                ):
                    return 1
                environment = create_fedora_environment(
                    engine, args.environment, args.image, approved=True,
                    wayland=args.wayland, pipewire=args.pipewire,
                )
                install_rpm(engine, environment.container_name, args.path, approved=True)
                candidates = rpm_package_executables(engine, environment.container_name, package.name)
                print(json.dumps({
                    "environment": asdict(environment),
                    "installed_package": package.name,
                    "version": package.version,
                    "release": package.release,
                    "executable_candidates": candidates,
                    "next_step": "distrobridge apps register --id <id> --name <name> --backend container --environment <environment> --family fedora --executable <candidate>" if candidates else "No executable candidates found; inspect package contents manually.",
                }, indent=2))
            elif args.fedora_action == "run":
                app_args = args.app_args[1:] if args.app_args[:1] == ["--"] else args.app_args
                return run_fedora_application(
                    engine, environment_container_name(args.environment), args.executable, app_args,
                )
            elif args.fedora_action == "remove":
                if not _approve(f"Remove Fedora environment {args.name!r} and permanently delete its installed packages?", args.yes):
                    return 1
                remove_fedora_environment(engine, args.name, approved=True)
                print(f"Removed Fedora environment: {args.name}")

        elif args.command == "environment":
            engine = _container_engine()
            if args.environment_action == "create":
                requested_session = []
                if args.wayland:
                    requested_session.append("Wayland display socket")
                if args.pipewire:
                    requested_session.append("PipeWire audio socket")
                session_text = (
                    " It will expose only these explicitly requested host sockets: "
                    + ", ".join(requested_session) + "."
                    if requested_session else ""
                )
                message = (
                    f"Create/start {args.name!r} using image {args.image!r}? "
                    "This may download an image and create a persistent container."
                    + session_text
                )
                if not _approve(message, args.yes):
                    return 1
                result = create_environment(
                    engine, args.name, args.image, approved=True,
                    wayland=args.wayland, pipewire=args.pipewire,
                )
                print(json.dumps(asdict(result), indent=2))

            elif args.environment_action == "remove":
                message = (
                    f"Remove {args.name!r} and permanently delete its container filesystem "
                    "and installed packages?"
                )
                if not _approve(message, args.yes):
                    return 1
                remove_environment(engine, args.name, approved=True)
                print(f"Removed environment: {args.name}")

        elif args.command == "install":
            package = inspect_deb(args.path)
            report = analyze_debian_package(package)
            if not report.architecture_compatible:
                raise RuntimeError(
                    "Package architecture is incompatible with this host; refusing installation."
                )

            engine = _container_engine()
            message = (
                f"Create/start {args.environment!r} if needed, pull {args.image!r} if missing, "
                f"then update APT and install {package.package}={package.version} "
                "inside that container?"
            )
            if not _approve(message, args.yes):
                return 1

            environment = create_environment(
                engine, args.environment, args.image, approved=True
            )
            install_deb(engine, environment.container_name, args.path, approved=True)
            candidates = package_executables(
                engine, environment.container_name, package.package
            )
            next_step = (
                f"distrobridge run --environment {args.environment} --command /path/to/executable"
                if candidates
                else "No executable candidates found; inspect package contents manually."
            )
            print(
                json.dumps(
                    {
                        "environment": asdict(environment),
                        "installed_package": package.package,
                        "version": package.version,
                        "executable_candidates": candidates,
                        "next_step": next_step,
                    },
                    indent=2,
                )
            )

        elif args.command == "run":
            if args.environment:
                return _run_debian(args)
            if args.path is None:
                raise ValueError(
                    "Provide an application path, or use --environment and --command"
                )
            if detect_file(args.path).format == "deb":
                raise ValueError(
                    "A .deb is a package, not a directly executable file. "
                    "Inspect it, then use 'distrobridge install'."
                )

            plan = plan_execution(args.path)
            print(
                json.dumps(
                    {
                        "path": plan.path,
                        "format": plan.format,
                        "strategy": plan.strategy,
                        "command": plan.command,
                        "warnings": plan.warnings,
                    },
                    indent=2,
                )
            )
            app_args = args.app_args[1:] if args.app_args[:1] == ["--"] else args.app_args
            return execute_plan(plan, app_args)

    except (OSError, ValueError, TypeError, RuntimeError, subprocess.TimeoutExpired) as exc:
        print(f"distrobridge: error: {exc}", file=sys.stderr)
        return 2

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
