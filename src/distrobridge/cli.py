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
from distrobridge.detection import detect_file
from distrobridge.engine import execute_plan, plan_execution
from distrobridge.inspection import inspect_elf, inspect_jar, as_dict
from distrobridge.runtimes import discover_java, runtime_dict
from distrobridge.system import host_info


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="distrobridge", description="Inspect and run Linux applications across distributions.")
    parser.add_argument("--version", action="version", version=f"DistroBridge {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("info", help="Show host information")
    sub.add_parser("doctor", help="Check optional host tools and runtimes")
    detect = sub.add_parser("detect", help="Identify an application without executing it")
    detect.add_argument("path", type=Path)
    inspect = sub.add_parser("inspect", help="Inspect application metadata without executing it")
    inspect.add_argument("path", type=Path)
    java = sub.add_parser("runtimes", help="List installed Java runtimes")
    java.add_argument("--json", action="store_true")
    run = sub.add_parser("run", help="Plan and execute a supported native application")
    run.add_argument("--plan-only", action="store_true", help="Print plan without executing")
    run.add_argument("path", type=Path)
    run.add_argument("args", nargs=argparse.REMAINDER, help="Arguments passed to the application")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.command == "info":
            print(json.dumps(host_info(), indent=2))
        elif args.command == "doctor":
            for name in ("java", "readelf", "pacman", "apt-get", "podman", "distrobox"):
                print(f"{name:12} {shutil.which(name) or 'not found'}")
        elif args.command == "detect":
            print(json.dumps(asdict(detect_file(args.path)), indent=2))
        elif args.command == "inspect":
            detection = detect_file(args.path)
            if detection.format == "jar":
                data = as_dict(inspect_jar(args.path))
            elif detection.format in {"elf", "appimage"}:
                data = as_dict(inspect_elf(args.path))
            else:
                data = {"format": detection.format, "details": detection.details}
            print(json.dumps(data, indent=2))
        elif args.command == "runtimes":
            values = [runtime_dict(item) for item in discover_java()]
            print(json.dumps(values, indent=2) if args.json else "\n".join(
                f"Java {value['version'] or 'unknown'}: {value['executable']}" for value in values
            ) or "No Java runtime found")
        elif args.command == "run":
            plan = plan_execution(args.path)
            print(json.dumps({
                "path": plan.path, "format": plan.format, "strategy": plan.strategy,
                "command": plan.command, "warnings": plan.warnings,
            }, indent=2))
            if args.plan_only:
                return 0
            return execute_plan(plan, args.args)
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
        print(f"distrobridge: error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
