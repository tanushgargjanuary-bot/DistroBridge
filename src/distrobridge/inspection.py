"""Safe metadata inspection for ELF binaries and Java archives."""
from __future__ import annotations

import re
import shutil
import struct
import subprocess
import time
import zipfile
from dataclasses import asdict, dataclass
from pathlib import Path, PurePosixPath

MAX_JAR_ARCHIVE_SIZE = 512 * 1024 * 1024
MAX_JAR_ENTRIES = 100_000
MAX_JAR_MANIFEST_SIZE = 1024 * 1024
MAX_ELF_VERSION_OUTPUT = 2 * 1024 * 1024
MAX_VERSIONED_LIBRARIES = 128
MAX_ELF_NOTE_OUTPUT = 1024 * 1024
MAX_ELF_DYNAMIC_OUTPUT = 1024 * 1024
MAX_ELF_DEPENDENCY_DEPTH = 8
MAX_ELF_DEPENDENCY_NODES = 256
MAX_ELF_DEPENDENCY_SECONDS = 30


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
    version_missing: tuple[tuple[str, str], ...] = ()
    version_unknown: tuple[str, ...] = ()
    version_checked: bool = True
    isa_level: str | None = None
    isa_checked: bool = False
    transitive_resolved: tuple[tuple[str, str, str], ...] = ()
    transitive_missing: tuple[str, ...] = ()
    transitive_incompatible: tuple[tuple[str, str], ...] = ()
    transitive_unknown: tuple[str, ...] = ()
    interpreter_status: str = "not-checked"
    transitive_version_missing: tuple[tuple[str, str], ...] = ()
    transitive_version_unknown: tuple[str, ...] = ()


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


def parse_elf_version_requirements(output: str) -> dict[str, tuple[str, ...]]:
    """Extract required symbol-version names grouped by their ELF dependency."""
    requirements: dict[str, set[str]] = {}
    current_file: str | None = None
    in_needs = False
    for line in output.splitlines():
        if "Version needs section" in line:
            in_needs = True
            current_file = None
            continue
        if line.startswith("Version ") and "section" in line:
            in_needs = False
            current_file = None
            continue
        if not in_needs:
            continue
        file_match = re.search(r"\bFile:\s*(\S+)", line)
        if file_match:
            current_file = file_match.group(1)
            requirements.setdefault(current_file, set())
        name_match = re.search(r"\bName:\s*(\S+)", line)
        flags_match = re.search(r"\bFlags:\s*(\S+)", line)
        if name_match and current_file:
            # Missing weak version requirements do not make the loader reject the binary.
            if flags_match and "WEAK" in flags_match.group(1):
                continue
            requirements[current_file].add(name_match.group(1))
    return {name: tuple(sorted(versions)) for name, versions in requirements.items()}


def parse_elf_version_definitions(output: str) -> set[str]:
    """Extract version names exported by an ELF shared library."""
    definitions: set[str] = set()
    in_definitions = False
    for line in output.splitlines():
        if "Version definition section" in line:
            in_definitions = True
            continue
        if line.startswith("Version ") and "section" in line:
            in_definitions = False
            continue
        if in_definitions:
            name_match = re.search(r"\bName:\s*(\S+)", line)
            if name_match:
                definitions.add(name_match.group(1))
    return definitions



def parse_x86_isa_requirement(output: str) -> str | None:
    """Return the GNU property x86-64 ISA level required by an ELF file."""
    match = re.search(r"x86 ISA needed:\s*(x86-64-v[2-4])\b", output, re.IGNORECASE)
    return match.group(1).lower() if match else None


def _expand_origin_tokens(value: str, origin: Path) -> str | None:
    """Expand supported ORIGIN tokens using an absolute declaring-object directory."""
    if "$ORIGIN" not in value and "${ORIGIN}" not in value:
        return value
    try:
        origin_directory = str(origin.resolve())
    except (OSError, RuntimeError):
        return None
    return value.replace("${ORIGIN}", origin_directory).replace("$ORIGIN", origin_directory)


def _expand_needed_path(value: str, origin: Path) -> str | None:
    """Expand supported dynamic tokens in a slash-containing DT_NEEDED pathname."""
    if "/" not in value:
        return None
    expanded = _expand_origin_tokens(value, origin)
    if expanded is None or "$" in expanded or not Path(expanded).is_absolute():
        return None
    return expanded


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
    interpreter_status = "not-required"
    needed: tuple[str, ...] = ()
    missing: tuple[str, ...] = ()
    rpath: tuple[str, ...] = ()
    runpath: tuple[str, ...] = ()
    resolved: list[tuple[str, str]] = []
    incompatible: list[tuple[str, str]] = []
    version_missing: list[tuple[str, str]] = []
    version_unknown: list[str] = []
    transitive_resolved: list[tuple[str, str, str]] = []
    transitive_missing: list[str] = []
    transitive_incompatible: list[tuple[str, str]] = []
    transitive_unknown: list[str] = []
    transitive_version_missing: list[tuple[str, str]] = []
    transitive_version_unknown: list[str] = []
    version_checked = True
    isa_level: str | None = None
    isa_checked = False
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
            if interpreter:
                interpreter_path = Path(interpreter)
                if not interpreter_path.exists() or not interpreter_path.is_file():
                    interpreter_status = "missing"
                else:
                    try:
                        with interpreter_path.open("rb") as interpreter_file:
                            interpreter_header = interpreter_file.read(20)
                        if len(interpreter_header) < 20 or interpreter_header[:4] != b"\x7fELF":
                            interpreter_status = "incompatible"
                        elif _library_matches_elf(interpreter, elf_class, data, machine):
                            interpreter_status = "compatible"
                        else:
                            interpreter_status = "incompatible"
                    except OSError:
                        interpreter_status = "unknown"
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
                    expanded = _expand_origin_tokens(raw_dir, target.parent)
                    if expanded is None or "$" in expanded:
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
            # DT_RUNPATH supersedes DT_RPATH when both tags are present.
            root_search_dirs = runpath_dirs if runpath_match else rpath_dirs
            inherited_root_rpath = tuple(rpath_dirs) if rpath_match and not runpath_match else ()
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
                    if "/" in name:
                        expanded_path = _expand_needed_path(name, target.parent)
                        if expanded_path is None:
                            warnings.append(
                                "Relative DT_NEEDED path depends on runtime working directory "
                                "or an unresolved dynamic token: " + name
                            )
                            continue
                        candidates = [expanded_path]
                    else:
                        candidates = (
                            [str(directory / name) for directory in root_search_dirs]
                            + cache_paths.get(name, [])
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

                # Walk the declared DT_NEEDED graph without loading any target library.
                # Every node and readelf invocation is bounded; cycles are deduplicated.
                queue: list[tuple[str, int, tuple[Path, ...]]] = [
                    (library_path, 1, inherited_root_rpath) for _, library_path in resolved
                ]
                visited: set[tuple[str, tuple[str, ...]]] = set()
                version_definitions_cache: dict[str, set[str] | None] = {}
                dependency_deadline = time.monotonic() + MAX_ELF_DEPENDENCY_SECONDS
                while queue:
                    if time.monotonic() >= dependency_deadline:
                        transitive_unknown.append("dependency graph inspection time limit reached")
                        break
                    parent_path, depth, inherited_rpath_dirs = queue.pop(0)
                    try:
                        canonical_parent = str(Path(parent_path).resolve(strict=True))
                    except OSError:
                        transitive_unknown.append(parent_path)
                        continue
                    visit_key = (canonical_parent, tuple(str(item) for item in inherited_rpath_dirs))
                    if visit_key in visited:
                        continue
                    visited.add(visit_key)
                    if len(visited) > MAX_ELF_DEPENDENCY_NODES:
                        transitive_unknown.append("dependency graph node limit reached")
                        break
                    if depth > MAX_ELF_DEPENDENCY_DEPTH:
                        transitive_unknown.append(f"dependency depth limit reached at {parent_path}")
                        continue
                    try:
                        dynamic = subprocess.run(
                            [readelf, "-d", parent_path],
                            capture_output=True, text=True, check=False,
                            timeout=max(1, min(10, dependency_deadline - time.monotonic())),
                        )
                    except (subprocess.TimeoutExpired, OSError):
                        transitive_unknown.append(parent_path)
                        continue
                    if (dynamic.returncode != 0
                            or len(dynamic.stdout) + len(dynamic.stderr) > MAX_ELF_DYNAMIC_OUTPUT):
                        transitive_unknown.append(parent_path)
                        continue
                    nested_needed = tuple(dict.fromkeys(
                        re.findall(r"Shared library: \[([^\]]+)\]", dynamic.stdout)
                    ))
                    rpath_match_nested = re.search(
                        r"\(RPATH\).*?Library rpath: \[([^\]]*)\]", dynamic.stdout
                    )
                    runpath_match_nested = re.search(
                        r"\(RUNPATH\).*?Library runpath: \[([^\]]*)\]", dynamic.stdout
                    )
                    if (nested_needed):
                        try:
                            requirement_result = subprocess.run(
                                [readelf, "--version-info", parent_path],
                                capture_output=True, text=True, check=False,
                                timeout=max(1, min(10, dependency_deadline - time.monotonic())),
                            )
                        except (subprocess.TimeoutExpired, OSError):
                            requirement_result = None
                        if (requirement_result is None or requirement_result.returncode != 0
                                or len(requirement_result.stdout) + len(requirement_result.stderr) > MAX_ELF_VERSION_OUTPUT):
                            transitive_version_unknown.append(parent_path)
                            nested_requirements = {}
                        else:
                            nested_requirements = parse_elf_version_requirements(requirement_result.stdout)
                            if len(nested_requirements) > MAX_VERSIONED_LIBRARIES:
                                transitive_version_unknown.append(parent_path)
                                nested_requirements = {}
                    else:
                        nested_requirements = {}
                    unresolved_token = False
                    def nested_dirs(match, parent=parent_path):
                        nonlocal unresolved_token
                        result_dirs = []
                        for raw_dir in (match.group(1).split(":") if match else []):
                            if not raw_dir:
                                continue
                            expanded = _expand_origin_tokens(raw_dir, Path(parent).parent)
                            if expanded is None or "$" in expanded:
                                unresolved_token = True
                                continue
                            candidate_dir = Path(expanded)
                            if not candidate_dir.is_absolute():
                                candidate_dir = Path(parent).parent / candidate_dir
                            result_dirs.append(candidate_dir)
                        return result_dirs
                    nested_rpath_dirs = nested_dirs(rpath_match_nested)
                    nested_runpath_dirs = nested_dirs(runpath_match_nested)
                    own_rpath_dirs = [] if runpath_match_nested else nested_rpath_dirs
                    effective_rpath_dirs = list(inherited_rpath_dirs)
                    for directory in own_rpath_dirs:
                        if directory not in effective_rpath_dirs:
                            effective_rpath_dirs.append(directory)
                    # RPATH is inherited down the dependency chain; RUNPATH applies
                    # only to this object's direct dependencies.
                    for dependency in nested_needed:
                        if "/" in dependency:
                            expanded_path = _expand_needed_path(
                                dependency, Path(parent_path).parent
                            )
                            if expanded_path is None:
                                transitive_unknown.append(
                                    "Relative DT_NEEDED path depends on runtime working directory "
                                    "or an unresolved dynamic token: "
                                    f"{dependency} required by {parent_path}"
                                )
                                continue
                            candidates = [expanded_path]
                        else:
                            candidates = (
                                [str(directory / dependency) for directory in effective_rpath_dirs]
                                + [str(directory / dependency) for directory in nested_runpath_dirs]
                                + cache_paths.get(dependency, [])
                                + [str(directory / dependency) for directory in standard_dirs]
                            )
                        selected = None
                        wrong_arch = []
                        for candidate in candidates:
                            if not Path(candidate).is_file():
                                continue
                            if _library_matches_elf(candidate, elf_class, data, machine):
                                selected = candidate
                                break
                            wrong_arch.append(candidate)
                        if selected:
                            transitive_resolved.append((parent_path, dependency, selected))
                            required_versions = nested_requirements.get(dependency, ())
                            if required_versions:
                                if selected not in version_definitions_cache:
                                    try:
                                        definition_result = subprocess.run(
                                            [readelf, "--version-info", selected],
                                            capture_output=True, text=True, check=False,
                                            timeout=max(1, min(10, dependency_deadline - time.monotonic())),
                                        )
                                    except (subprocess.TimeoutExpired, OSError):
                                        definition_result = None
                                    if (definition_result is None or definition_result.returncode != 0
                                            or len(definition_result.stdout) + len(definition_result.stderr) > MAX_ELF_VERSION_OUTPUT):
                                        version_definitions_cache[selected] = None
                                    else:
                                        version_definitions_cache[selected] = parse_elf_version_definitions(
                                            definition_result.stdout
                                        )
                                definitions = version_definitions_cache[selected]
                                if definitions is None or not definitions:
                                    transitive_version_unknown.append(selected)
                                else:
                                    transitive_version_missing.extend(
                                        (dependency, version) for version in required_versions
                                        if version not in definitions
                                    )
                            queue.append((selected, depth + 1, tuple(effective_rpath_dirs)))
                        elif wrong_arch:
                            transitive_incompatible.extend((dependency, item) for item in wrong_arch)
                        elif unresolved_token:
                            transitive_unknown.append(f"{dependency} required by {parent_path}")
                        else:
                            transitive_missing.append(f"{dependency} required by {parent_path}")
        elif result is not None:
            warnings.append("readelf could not fully inspect program headers/dynamic section")
        if result is not None and result.returncode == 0:
            try:
                note_result = subprocess.run(
                    [readelf, "-n", str(target)],
                    capture_output=True, text=True, check=False, timeout=10,
                )
            except subprocess.TimeoutExpired:
                note_result = None
            if (note_result is None or note_result.returncode != 0
                    or len(note_result.stdout) + len(note_result.stderr) > MAX_ELF_NOTE_OUTPUT):
                warnings.append("ELF GNU property notes could not be inspected")
            else:
                isa_level = parse_x86_isa_requirement(note_result.stdout)
                isa_checked = True
        if result is not None and result.returncode == 0 and needed and resolved:
            try:
                version_result = subprocess.run(
                    [readelf, "--version-info", str(target)],
                    capture_output=True, text=True, check=False, timeout=10,
                )
            except subprocess.TimeoutExpired:
                version_result = None
            if (
                version_result is None
                or version_result.returncode != 0
                or len(version_result.stdout) + len(version_result.stderr) > MAX_ELF_VERSION_OUTPUT
            ):
                version_checked = False
                warnings.append("ELF symbol-version requirements could not be inspected")
            else:
                requirements = parse_elf_version_requirements(version_result.stdout)
                if len(requirements) > MAX_VERSIONED_LIBRARIES:
                    version_checked = False
                    warnings.append("ELF symbol-version dependency count exceeds the inspection limit")
                else:
                    resolved_paths = dict(resolved)
                    for soname, required_versions in requirements.items():
                        library_path = resolved_paths.get(soname)
                        if not library_path:
                            continue
                        try:
                            library_result = subprocess.run(
                                [readelf, "--version-info", library_path],
                                capture_output=True, text=True, check=False, timeout=10,
                            )
                        except subprocess.TimeoutExpired:
                            library_result = None
                        if (
                            library_result is None
                            or library_result.returncode != 0
                            or len(library_result.stdout) + len(library_result.stderr) > MAX_ELF_VERSION_OUTPUT
                        ):
                            version_checked = False
                            version_unknown.append(soname)
                            continue
                        definitions = parse_elf_version_definitions(library_result.stdout)
                        if not definitions and required_versions:
                            version_checked = False
                            version_unknown.append(soname)
                            continue
                        version_missing.extend(
                            (soname, version)
                            for version in required_versions
                            if version not in definitions
                        )
    else:
        warnings.append("readelf unavailable; shared-library dependencies and interpreter are unknown")
    return ElfInfo(
        32 if elf_class == 1 else 64, endian, _elf_machine(machine), interpreter,
        needed, static, bool(readelf), elf_type, missing, tuple(warnings),
        rpath, runpath, tuple(resolved), tuple(incompatible),
        tuple(version_missing), tuple(version_unknown), version_checked, isa_level, isa_checked,
        tuple(transitive_resolved), tuple(dict.fromkeys(transitive_missing)),
        tuple(transitive_incompatible), tuple(dict.fromkeys(transitive_unknown)),
        interpreter_status, tuple(transitive_version_missing),
        tuple(dict.fromkeys(transitive_version_unknown)),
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
