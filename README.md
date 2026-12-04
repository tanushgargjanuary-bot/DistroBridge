# DistroBridge

**An intelligent cross-distribution Linux application compatibility manager.**

DistroBridge inspects Linux application artifacts and selects a native execution strategy when the host can support it. When a Debian package needs a Debian userspace, DistroBridge can use an isolated rootless container instead of modifying the host distribution.

> **Status: early development.** Phase 6 adds structured application diagnostics and approved repair of missing DistroBridge-owned desktop entries. GUI/audio forwarding for container apps is not implemented.

## Capabilities

- Standard-library-only runtime CLI; no Typer or Rich runtime dependencies
- Java runtime discovery, JAR manifest inspection and Java execution
- ELF metadata inspection using readelf; never uses ldd on untrusted files
- AppImage signature checks and native execution planning
- Debian .deb control metadata inspection without extracting package payloads
- Debian dependency groups, alternatives, version constraints, architecture qualifiers and build profiles
- Read-only Arch/Debian host package inventory
- Data-driven Debian-to-host package candidate mapping (explicitly not treated as ABI proof)
- Explainable native/container/blocked/unknown strategy analysis for ELF binaries and Debian packages
- JSON compatibility reports with satisfied, missing, conflicting and unknown evidence
- Rootless Podman (preferred) or rootless Docker detection
- Persistent Debian stable-slim environments with explicit create/install/remove approval
- Package installation and terminal application execution inside the container
- Host package databases and libraries are not modified by Debian package installation
- XDG application registry with atomic JSON persistence and schema validation
- Unified native and rootless Debian-container application registration and launch commands
- DistroBridge-owned desktop entries, launcher wrappers and validated PNG/SVG icon copies\n- Structured application diagnostics with stable codes, evidence, severity and repairability\n- Non-mutating repair plans and explicitly approved desktop-entry regeneration

## Requirements

- Linux and Python 3.10+
- readelf from binutils recommended for ELF dependency inspection
- Java runtime only for running JAR applications
- Rootless Podman (preferred) or rootless Docker for Debian compatibility

## Run from a checkout

~~~bash
git clone https://github.com/tanushgargjanuary-bot/DistroBridge.git
cd DistroBridge
./bin/distrobridge --help
./bin/distrobridge doctor
~~~

The launcher uses system Python directly. No virtual environment, pip install, or PYTHONPATH setup is required.

## Debian package workflow

Inspect a package without installing or extracting its payload. The compatibility report includes host inventory evidence and a strategy recommendation:

~~~bash
./bin/distrobridge detect ./application.deb
./bin/distrobridge inspect ./application.deb
./bin/distrobridge compatibility ./application.deb
./bin/distrobridge compatibility ./application-binary
~~~

The strategy field is one of `native`, `container`, `blocked`, or `unknown`. Evidence levels are descriptive (`high`, `conditional`, `low`), not numerical probabilities. An installed package-name mapping is reported as unknown until ABI and version compatibility are verified. Compatibility analysis is read-only; it does not refresh repositories, install packages, create containers, or execute the inspected application.

Create a persistent isolated Debian environment:

~~~bash
./bin/distrobridge environment create debian-stable
./bin/distrobridge environments
~~~

Install a package. DistroBridge asks for approval before pulling an image, creating/starting a container, updating APT, or installing the package:

~~~bash
./bin/distrobridge install ./application.deb
~~~

Use --yes only when explicitly approving those actions. After installation, DistroBridge reports executable candidates. Select the correct application executable and run it:

~~~bash
./bin/distrobridge run --environment debian-stable --command /usr/bin/example-app
~~~

## Application management

Register a native ELF, AppImage or JAR application:

~~~bash
./bin/distrobridge apps register --id example-app --name "Example App" --backend native --path ./Example.AppImage
./bin/distrobridge apps list
./bin/distrobridge apps show example-app
~~~

Register an application already installed inside a Debian environment:

~~~bash
./bin/distrobridge apps register --id debian-tool --name "Debian Tool" --backend container --environment debian-stable --executable /usr/bin/example-tool --terminal
~~~

Create a desktop launcher. DistroBridge asks before writing to the user's applications menu:

~~~bash
./bin/distrobridge apps desktop-install example-app
~~~

Launch directly or from the desktop menu. Arguments after `--` are passed without shell interpolation:

~~~bash
./bin/distrobridge apps launch example-app -- --verbose "two words"
~~~

Remove a desktop entry or registration. The application artifact and container are preserved:

~~~bash
./bin/distrobridge apps desktop-remove example-app
./bin/distrobridge apps remove example-app
~~~

The registry is stored at `$XDG_DATA_HOME/distrobridge/apps.json` (default `~/.local/share/distrobridge/apps.json`). Desktop entries are written to `$XDG_DATA_HOME/applications`; DistroBridge-owned icons and launcher wrappers live under `$XDG_DATA_HOME/distrobridge`. Registration, desktop integration and removal request approval; `--yes` explicitly approves. Container terminal apps request an interactive host TTY; graphical display/audio forwarding remains unsupported.

Remove an environment and all packages/files stored inside it:

~~~bash
./bin/distrobridge environment remove debian-stable
~~~

## Diagnostics and repair\n\nInspect all registered applications or one application. These commands are read-only:\n\n~~~bash\n./bin/distrobridge doctor --json\n./bin/distrobridge apps diagnose\n./bin/distrobridge apps diagnose example-app\n./bin/distrobridge apps repair-plan example-app\n~~~\n\nThe JSON findings include stable diagnostic codes, severity, evidence, and separate flags for diagnosability, repairability, safe automation, and required user action. DistroBridge does not execute applications during diagnosis and never uses `ldd` on inspected files.\n\nThe only automated repair in this phase is regeneration of a missing DistroBridge-owned desktop entry for an existing native application payload:\n\n~~~bash\n./bin/distrobridge apps repair example-app\n~~~\n\nThe command requests approval; use `--yes` only when explicitly approving the write. It verifies that the resulting desktop entry exists. Missing payloads, broken registry data, missing libraries, and container failures require user action. DistroBridge preserves an unreadable registry instead of replacing it.\n\n## Container security model

- Only rootless Podman or rootless Docker is accepted. Rootful daemons are rejected.
- Containers are not privileged; all Linux capabilities are dropped and no-new-privileges is enabled.
- No host root filesystem or broad host directory mounts are added.
- A Debian environment has bridge networking so APT can retrieve packages. This is an explicit network-enabled environment, not an offline sandbox.
- Package inspection reads only the control archive. It does not extract or execute package payloads or maintainer scripts on the host.
- Package installation runs inside the Debian container after explicit approval.
- Application execution uses an unprivileged container UID and does not automatically expose host display/audio sockets.

Containers are not a complete security boundary for hostile software. Do not run untrusted applications unless you accept the risks of executing them in a container.

## Known limitations

- Dependency expressions are parsed, but full Debian version comparison and dependency satisfiability are delegated to APT.
- ELF analysis resolves declared libraries through RPATH/RUNPATH, the linker cache and standard paths, and checks library ELF class/machine. It does not prove symbol-version compatibility, account for every runtime `dlopen` call, or reproduce the process `LD_LIBRARY_PATH` environment.
- The control archive parser currently supports gzip, xz and bzip2 compression; zstd-compressed control archives are not yet supported.
- The initial environment is Debian stable-slim; arbitrary distributions and cross-architecture emulation are not supported.
- GUI applications in containers need display/audio forwarding, which is not implemented in this phase. Container desktop entries do not imply GUI compatibility.
- Icons are supplied by the user in this phase; automatic icon extraction from Debian package payloads is not implemented.
- The application registry and desktop integration are user-scoped. Removing an app registration does not uninstall its package or delete its application artifact.
- Applications that need kernel modules, host drivers, privileged services, or special hardware access may not work in a container.
- The environment uses bridge networking for package installation and runtime.
- Application executable discovery is heuristic. Confirm the correct path before running it.

## Development

~~~bash
python3 -m pip install -e '.[dev]'
ruff check .
pytest
~~~

Development dependencies are optional and are not runtime dependencies.

## Roadmap

1. Foundation and CLI
2. Native application support (JAR, AppImage, ELF)
3. Debian compatibility engine
4. Intelligent dependency resolution and cross-distribution package mapping — current
5. Desktop integration and application registry — current
6. Diagnostics and repair
7. Security, integration testing and hardening
8. v1.0 release

## License

MIT. See LICENSE.
