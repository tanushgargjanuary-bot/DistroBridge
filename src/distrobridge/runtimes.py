"""Discovery of installed Java runtimes without modifying the host."""
from __future__ import annotations

import re
import shutil
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path


@dataclass(frozen=True)
class JavaRuntime:
    executable: str
    version: str | None
    major: int | None
    vendor: str | None


def parse_java_version(output: str) -> tuple[str | None, int | None]:
    match = re.search(r'version "([^"]+)"', output) or re.search(r"openjdk\s+([0-9][^\s]*)", output, re.IGNORECASE)
    if not match:
        return None, None
    version = match.group(1)
    first = version.split(".", 1)[0]
    if first == "1":
        parts = version.split(".")
        major = int(parts[1].split("_", 1)[0]) if len(parts) > 1 and parts[1].split("_", 1)[0].isdigit() else None
    else:
        major_match = re.match(r"(\d+)", first)
        major = int(major_match.group(1)) if major_match else None
    return version, major


def discover_java(extra_paths: tuple[str, ...] = ()) -> list[JavaRuntime]:
    candidates: list[str] = []
    found = shutil.which("java")
    if found:
        candidates.append(found)
    for root in (Path("/usr/lib/jvm"), Path("/usr/java")):
        if root.is_dir():
            candidates.extend(str(p / "bin/java") for p in root.iterdir() if (p / "bin/java").is_file())
    candidates.extend(extra_paths)
    runtimes: list[JavaRuntime] = []
    seen: set[str] = set()
    for candidate in candidates:
        resolved = str(Path(candidate).expanduser().resolve())
        if resolved in seen or not Path(resolved).is_file():
            continue
        seen.add(resolved)
        try:
            result = subprocess.run([resolved, "-version"], capture_output=True, text=True, timeout=5, check=False)
        except (OSError, subprocess.TimeoutExpired):
            continue
        output = result.stderr + result.stdout
        version, major = parse_java_version(output)
        vendor = output.strip().splitlines()[0] if output.strip() else None
        runtimes.append(JavaRuntime(resolved, version, major, vendor))
    return sorted(runtimes, key=lambda item: (item.major or 0, item.executable), reverse=True)


def runtime_dict(runtime: JavaRuntime) -> dict[str, object]:
    return asdict(runtime)
