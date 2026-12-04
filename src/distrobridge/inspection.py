"""Safe metadata inspection for ELF binaries and Java archives."""
from __future__ import annotations

import re
import shutil
import struct
import subprocess
import zipfile
from dataclasses import asdict, dataclass
from pathlib import Path, PurePosixPath

MAX_JAR_ARCHIVE_SIZE = 512 * 1024 * 1024
MAX_JAR_ENTRIES = 100_000
MAX_JAR_MANIFEST_SIZE = 1024 * 1024


@dataclass(frozen=True)
class ElfInfo:
    bits: int
    endian: str
    machine: str
    interpreter: str | None
    needed: tuple[str, ...]
    static: bool
    readelf_available: bool
    elf_type: str
    missing: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()
    rpath: tuple[str, ...] = ()
    runpath: tuple[str, ...] = ()
    resolved: tuple[tuple[str, str], ...] = ()
    incompatible: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class JarInfo:
    main_class: str | None
    automatic_module_name: str | None
    implementation_title: str | None
    implementation_version: str | None
    multi_release: bool
    manifest_present: bool
    minimum_java_major: int | None


def _elf_machine(raw: int) -> str:
    return {3: "x86", 40: "ARM", 62: "x86_64", 183: "AArch64", 243: "RISC-V"}.get(raw, f"unknown ({raw})")


def _library_matches_elf(path: str, elf_class: int, data: int, machine: int) -> bool:
    try:
        with Path(path).open("rb") as stream:
            header = stream.read(20)
        if len(header) < 20 or header[:4] != b"\x7fELF":
            return False
        if header[4] != elf_class or header[5] != data:
            return False
        byte_order = "<" if data == 1 else ">"
        return struct.unpack(f"{byte_order}H", header[18:20])[0] == machine
    except OSError:
        return False


def inspect_elf(path: str | Path) -> ElfInfo:
    target = Path(path).expanduser()
    with target.open("rb") as stream:
        header = stream.read(64)
    if len(header) < 20 or header[:4] != b"\x7fELF":
        raise ValueError(f"Not a valid ELF header: {target}")
    elf_class, data = header[4], header[5]
    if elf_class not in (1, 2) or data not in (1, 2):
        raise ValueError("Unsupported or malformed ELF class/endianness")
    endian = "little" if data == 1 else "big"
    byte_order = "<" if data == 1 else ">"
    machine = struct.unpack(f"{byte_order}H", header[18:20])[0]
    elf_type_code = struct.unpack(f"{byte_order}H", header[16:18])[0]
    elf_type = {1: "ET_REL", 2: "ET_EXEC", 3: "ET_DYN"}.get(elf_type_code, f"unknown ({elf_type_code})")
    interpreter = None
    needed: tuple[str, ...] = ()
    missing: tuple[str, ...] = ()
    rpath: tuple[str, ...] = ()
    runpath: tuple[str, ...] = ()
    resolved: list[tuple[str, str]] = []
    incompatible: list[tuple[str, str]] = []
    static = True
    warnings: list[str] = []
    readelf = shutil.which("readelf")
    if readelf:
        # readelf parses metadata; unlike ldd it does not load the target's libraries.
        try:
            result = subprocess.run(
                [readelf, "-h", "-l", "-d", str(target)],
                capture_output=True, text=True, check=False, timeout=10,
            )
        except subprocess.TimeoutExpired:
            result = None
            warnings.append("readelf inspection timed out")
        if result is not None and result.returncode == 0:
            output = result.stdout
            match = re.search(r"Requesting program interpreter:\s*([^\]]+)", output)
            interpreter = match.group(1).strip() if match else None
            type_match = re.search(r"^\s*Type:\s*(.+)$", output, re.MULTILINE)
            if type_match:
                elf_type = f"{elf_type} ({type_match.group(1).strip()})"
            needed = tuple(dict.fromkeys(re.findall(r"Shared library: \[([^\]]+)\]", output)))
            rpath_match = re.search(r"\(RPATH\).*?Library rpath: \[([^\]]*)\]", output)
            runpath_match = re.search(r"\(RUNPATH\).*?Library runpath: \[([^\]]*)\]", output)
            rpath = tuple(item for item in (rpath_match.group(1).split(":") if rpath_match else []) if item)
            runpath = tuple(item for item in (runpath_match.group(1).split(":") if runpath_match else []) if item)
            static = not bool(needed or interpreter)

            def expand_search_paths(values: tuple[str, ...]) -> list[Path]:
                paths: list[Path] = []
                for raw_dir in values:
                    expanded = raw_dir.replace("${ORIGIN}", str(target.parent)).replace("$ORIGIN", str(target.parent))
                    if "$" in expanded:
                        warnings.append(f"Unresolved ELF library path token: {raw_dir}")
                        continue
                    directory = Path(expanded)
                    if not directory.is_absolute():
                        directory = target.parent / directory
                    if directory not in paths:
                        paths.append(directory)
                return paths

            rpath_dirs = expand_search_paths(rpath)
            runpath_dirs = expand_search_paths(runpath)
            standard_dirs = [
                Path("/lib"), Path("/usr/lib"), Path("/lib64"),
                Path("/usr/lib64"), Path("/usr/local/lib"),
                Path("/lib/x86_64-linux-gnu"), Path("/usr/lib/x86_64-linux-gnu"),
            ]
            cache_paths: dict[str, list[str]] = {}
            if needed:
                ldconfig = shutil.which("ldconfig")
                if ldconfig:
                    try:
                        cache = subprocess.run(
                            [ldconfig, "-p"], capture_output=True, text=True,
                            check=False, timeout=10,
                        )
                        if cache.returncode == 0:
                            for line in cache.stdout.splitlines():
                                cache_match = re.match(r"\s*(\S+)\s+\(.*?\)\s+=>\s+(\S+)", line)
                                if cache_match:
                                    cache_paths.setdefault(cache_match.group(1), []).append(cache_match.group(2))
                        else:
                            warnings.append("ldconfig cache query failed; using filesystem search paths")
                    except subprocess.TimeoutExpired:
                        warnings.append("ldconfig cache query timed out; using filesystem search paths")

                unresolved: list[str] = []
                for name in needed:
                    candidates = (
                        [str(directory / name) for directory in rpath_dirs]
                        + cache_paths.get(name, [])
                        + [str(directory / name) for directory in runpath_dirs]
                        + [str(directory / name) for directory in standard_dirs]
                    )
                    wrong_architecture: list[str] = []
                    match_path = None
                    for candidate in candidates:
                        if not Path(candidate).is_file():
                            continue
                        if _library_matches_elf(candidate, elf_class, data, machine):
                            match_path = candidate
                            break
                        wrong_architecture.append(candidate)
                    if match_path:
                        resolved.append((name, match_path))
                    else:
                        unresolved.append(name)
                        incompatible.extend((name, candidate) for candidate in wrong_architecture)
                missing = tuple(unresolved)
        elif result is not None:
            warnings.append("readelf could not fully inspect program headers/dynamic section")
    else:
        warnings.append("readelf unavailable; shared-library dependencies and interpreter are unknown")
    return ElfInfo(
        32 if elf_class == 1 else 64, endian, _elf_machine(machine), interpreter,
        needed, static, bool(readelf), elf_type, missing, tuple(warnings),
        rpath, runpath, tuple(resolved), tuple(incompatible),
    )


def _manifest_attributes(raw: str) -> dict[str, str]:
    # JAR manifest continuation lines begin with one space.
    unfolded = re.sub(r"\r?\n ", "", raw)
    attrs: dict[str, str] = {}
    for line in unfolded.replace("\r\n", "\n").split("\n"):
        if not line or line.startswith(" ") or ":" not in line:
            continue
        key, value = line.split(":", 1)
        attrs[key.strip().lower()] = value.strip()
    return attrs


def inspect_jar(path: str | Path) -> JarInfo:
    target = Path(path).expanduser()
    if target.stat().st_size > MAX_JAR_ARCHIVE_SIZE:
        raise ValueError("JAR archive exceeds the 512 MiB inspection size limit")
    if not zipfile.is_zipfile(target):
        raise ValueError(f"Not a valid JAR/ZIP archive: {target}")
    with zipfile.ZipFile(target) as archive:
        entries = archive.infolist()
        if len(entries) > MAX_JAR_ENTRIES:
            raise ValueError("JAR archive contains too many entries")
        names = {}
        for entry in entries:
            member_path = PurePosixPath(entry.filename)
            if (
                entry.filename.startswith("/")
                or "\\" in entry.filename
                or "\x00" in entry.filename
                or ".." in member_path.parts
            ):
                raise ValueError("JAR archive contains an unsafe member path")
            key = entry.filename.upper()
            if key in names:
                raise ValueError(f"JAR archive contains duplicate member names: {entry.filename}")
            names[key] = entry
        manifest = names.get("META-INF/MANIFEST.MF")
        if manifest and manifest.file_size > MAX_JAR_MANIFEST_SIZE:
            raise ValueError("JAR manifest exceeds the 1 MiB inspection size limit")
        attrs = (
            _manifest_attributes(
                archive.read(manifest.filename).decode("utf-8", "replace")
            )
            if manifest else {}
        )
        class_versions: list[int] = []
        for entry in entries:
            name = entry.filename
            if not name.endswith(".class") or name.startswith("META-INF/versions/"):
                continue
            with archive.open(entry) as class_file:
                header = class_file.read(8)
            if len(header) == 8 and header[:4] == b"\xca\xfe\xba\xbe":
                class_versions.append(struct.unpack(">H", header[6:8])[0])
        major = max(class_versions, default=0)
        minimum_java = major - 44 if major >= 46 else (1 if major == 45 else None)
        return JarInfo(
            attrs.get("main-class"), attrs.get("automatic-module-name"),
            attrs.get("implementation-title"), attrs.get("implementation-version"),
            attrs.get("multi-release", "false").lower() == "true",
            manifest is not None, minimum_java,
        )


def as_dict(value: ElfInfo | JarInfo) -> dict[str, object]:
    return asdict(value)
