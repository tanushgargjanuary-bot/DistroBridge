# DistroBridge

**An intelligent cross-distribution Linux application compatibility manager.**

DistroBridge inspects Linux application artifacts and selects a native execution strategy when the host can support it. When a Debian package needs a Debian userspace, DistroBridge can use an isolated rootless container instead of modifying the host distribution.

> **Status: v0.8.0 preview.** Core inspection, Debian-container workflows, application registration, diagnostics and user-level installation are implemented. Opt-in Wayland/PipeWire forwarding is available with rootless Podman, but real-host GUI/audio and multi-distribution acceptance remain outstanding; see [RELEASING.md](RELEASING.md) before treating this as v1.0.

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
- Explicit, least-privilege Wayland and PipeWire socket forwarding for Podman environments
- Persistent Debian stable-slim environments with explicit create/install/remove approval
- Package installation and terminal application execution inside the container
- Host package databases and libraries are not modified by Debian package installation
- XDG application registry with atomic JSON persistence and schema validation
- Unified native and rootless Debian-container application registration and launch commands
- DistroBridge-owned desktop entries, launcher wrappers and validated PNG/SVG icon copies
- Structured application diagnostics and approval-gated desktop-entry repair
- Rootless engine enforcement, CPU/memory/PID limits and isolated IPC/UTS namespaces
- CI wheel-build validation and optional real-container smoke testing

## Install for the current user

From a source checkout:

~~~bash
sh ./install.sh
~/.local/bin/distrobridge --version
~/.local/bin/distrobridge doctor
~~~

The installer copies the standard-library-only application to `~/.local`; it does not use pip, a virtual environment, or sudo. Add `~/.local/bin` to `PATH` if needed. To remove it, run `sh ./uninstall.sh` from the same source checkout. For a custom prefix, set `DISTROBRIDGE_PREFIX` for both commands.

You can also run directly from a checkout with `./bin/distrobridge`.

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

The registry is stored at `$XDG_DATA_HOME/distrobridge/apps.json` (default `~/.local/share/distrobridge/apps.json`). Desktop entries are written to `$XDG_DATA_HOME/applications`; DistroBridge-owned icons and launcher wrappers live under `$XDG_DATA_HOME/distrobridge`. Registration, desktop integration and removal request approval; `--yes` explicitly approves. Container terminal apps request an interactive host TTY. Optional Wayland and PipeWire socket forwarding is available only when explicitly selected at environment creation with rootless Podman; see the security notes below.

Optional desktop/audio forwarding (Wayland and PipeWire only) must be selected when the environment is created. Each requested socket is validated and mounted individually; the entire host runtime directory is never mounted:

~~~bash
./bin/distrobridge environment create debian-desktop --wayland --pipewire
~~~

This requires an active session with XDG_RUNTIME_DIR, WAYLAND_DISPLAY and/or the PipeWire pipewire-0 socket. Forwarding grants the container access to the corresponding desktop/audio service. It is unavailable with Docker. Existing environments cannot be retrofitted; remove and recreate them to change forwarding. X11, PulseAudio socket forwarding, DBus, portals, clipboard and GPU acceleration are not supported. Session restarts can invalidate mounted sockets; recreate the environment if a stale-socket error appears.

Remove an environment and all packages/files stored inside it:

~~~bash
./bin/distrobridge environment remove debian-stable
~~~

## Diagnostics and repair

Inspect all registered applications or one application. These commands are read-only:

~~~bash
./bin/distrobridge doctor --json
./bin/distrobridge apps diagnose
./bin/distrobridge apps diagnose example-app
./bin/distrobridge apps repair-plan example-app
~~~

The JSON findings include stable diagnostic codes, severity, evidence, and separate flags for diagnosability, repairability, safe automation, and required user action. DistroBridge does not execute applications during diagnosis and never uses `ldd` on inspected files.

The only automated repair in this phase is regeneration of a missing DistroBridge-owned desktop entry for an existing native application payload:

~~~bash
./bin/distrobridge apps repair example-app
~~~

The command requests approval; use `--yes` only when explicitly approving the write. It verifies that the resulting desktop entry exists. Missing payloads, broken registry data, missing libraries, and container failures require user action. DistroBridge preserves an unreadable registry instead of replacing it.

## Container security model

- Only rootless Podman or rootless Docker is accepted. Rootful daemons are rejected.
- Containers are not privileged; all Linux capabilities are dropped by default and no-new-privileges is enabled.
- Managed containers have CPU, memory, swap and PID limits, private IPC/UTS namespaces, and an init process.
- Every container operation checks that the selected engine is rootless.
- No host root filesystem or broad host directory mounts are added.
- A Debian environment has bridge networking so APT can retrieve packages. This is an explicit network-enabled environment, not an offline sandbox.
- Package inspection reads only the control archive. It does not extract or execute package payloads or maintainer scripts on the host.
- Package installation runs inside the Debian container after explicit approval.
- Terminal-only application execution uses UID 65534. If Wayland/PipeWire forwarding is explicitly enabled, the application runs as the mapped host UID/GID and receives only the selected socket mounts. Applications can interact with the services exposed through those sockets; this is not a hostile-code sandbox.
- Package-install temporary files are removed after the operation. A failed APT install may still leave partial package-manager changes; inspect dpkg state before retrying.

Containers are not a complete security boundary for hostile software. Do not run untrusted applications unless you accept the risks of executing them in a container.

## Known limitations

- Dependency expressions are parsed, but full Debian version comparison and dependency satisfiability are delegated to APT.
- ELF analysis resolves declared libraries through RPATH/RUNPATH, the linker cache and standard paths, and checks library ELF class/machine. It does not prove symbol-version compatibility, account for every runtime `dlopen` call, or reproduce the process `LD_LIBRARY_PATH` environment.
- The control archive parser currently supports gzip, xz and bzip2 compression; zstd-compressed control archives are not yet supported.
- The initial environment is Debian stable-slim; arbitrary distributions and cross-architecture emulation are not supported.
- Container GUI support is limited to opt-in Wayland socket forwarding; PipeWire audio is separately opt-in. X11, PulseAudio socket forwarding, DBus, portals, clipboard and GPU acceleration are not supported. A working display socket does not guarantee an application's toolkit dependencies are installed.
- Icons are supplied by the user in this phase; automatic icon extraction from Debian package payloads is not implemented.
- The application registry and desktop integration are user-scoped. Removing an app registration does not uninstall its package or delete its application artifact.
- Applications that need kernel modules, host drivers, privileged services, or special hardware access may not work in a container.
- The environment uses bridge networking for package installation and runtime.
- Application executable discovery is heuristic. Confirm the correct path before running it.

## Security policy

See [SECURITY.md](SECURITY.md) for the threat model, trust boundaries and private vulnerability-reporting process. Rootless containers share the host kernel and are not a complete sandbox. The Debian environment currently has bridge networking for both package installation and application runtime.

## Host acceptance

Run the maintainer acceptance harness after installing development dependencies (python3 -m pip install -e '.[dev]'):

~~~bash
./scripts/acceptance.sh
~~~

This reports host details, runs the test suite, and verifies user install/reinstall/uninstall. For a real rootless Podman or Docker lifecycle test, opt in explicitly; it may download the Debian image and creates then removes a uniquely named container:

~~~bash
./scripts/acceptance.sh --real-container
~~~

See [docs/COMPATIBILITY.md](docs/COMPATIBILITY.md) for the distinction between CI coverage, optional real-container tests, and unverified host combinations. The harness fails if a real-container test is requested but no rootless engine is available.

## Development

~~~bash
python3 -m pip install -e '.[dev]'
ruff check .
pytest
~~~

Development dependencies are optional and are not runtime dependencies.

## Project status and roadmap

Implemented milestones: foundation and CLI; native JAR/AppImage/ELF support; Debian rootless-container workflow; evidence-based dependency analysis; application registry and desktop integration; diagnostics and repair; security hardening; and user-scoped installation/release automation.

Remaining before v1.0: safe opt-in GUI/audio integration, real-host acceptance on Arch-based and Debian/Ubuntu systems, and validation of deeper runtime compatibility. See [RELEASING.md](RELEASING.md) and [docs/COMPATIBILITY.md](docs/COMPATIBILITY.md).

## License

MIT. See LICENSE.
