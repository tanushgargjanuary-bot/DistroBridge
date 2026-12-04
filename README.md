# DistroBridge

**An intelligent cross-distribution Linux application compatibility manager.**

DistroBridge inspects Linux application artifacts and selects a native execution strategy when the host can support it. When a Debian or RPM package needs its native userspace, DistroBridge can use an isolated rootless Debian or Fedora container instead of modifying the host distribution.

> **Status: v0.10.0 preview.** Core inspection, Debian and Fedora container workflows, unified native/Debian/Fedora application registration, diagnostics, user-level installation, and opt-in Debian and Fedora Wayland/PipeWire forwarding are implemented. An Omarchy 4.5.0 host acceptance run passed on 2026-12-04. Real rootless-container workflows on the maintainer host, Debian/Fedora host acceptance, and real Wayland/PipeWire protocol tests remain outstanding; see [docs/COMPATIBILITY.md](docs/COMPATIBILITY.md) and [RELEASING.md](RELEASING.md) before treating this as v1.0.

## Architecture

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for system boundaries, compatibility decision rules, safety invariants and extension guidance.

## Capabilities

- Standard-library-only runtime CLI; no Typer or Rich runtime dependencies
- Java runtime discovery, JAR manifest inspection and Java execution
- ELF metadata inspection using readelf; checks direct and transitive shared-library dependencies and their symbol versions, interpreter ELF compatibility and GNU x86-64 ISA requirements; never uses ldd on untrusted files
- AppImage signature checks and native execution planning
- Debian .deb control metadata inspection without extracting package payloads
- RPM metadata inspection (name, epoch/version/release, architecture, summary, requires, provides and conflicts) without reading or extracting payloads
- Rootless Podman Fedora environments for RPM installation through DNF
- Debian dependency groups, alternatives, version constraints, architecture qualifiers and build profiles
- Read-only Arch/Debian host package inventory
- Data-driven Debian-to-host package candidate mapping (explicitly not treated as ABI proof)
- Explainable native/container/blocked/unknown strategy analysis for ELF binaries and Debian packages
- JSON compatibility reports with per-check pass/fail/unknown/not-applicable evidence and an explainable final strategy
- Rootless Podman (preferred) or rootless Docker detection
- Persistent Debian stable-slim and Fedora 45 environments with explicit create/install/remove approval
- APT-based Debian and DNF-based Fedora package installation inside rootless containers
- Unprivileged terminal application execution inside both managed userspaces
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
- Rootless Podman (required for Fedora/RPM) or rootless Docker for Debian compatibility
- Fedora RPM workflows require rootless Podman and `slirp4netns`; Debian supports rootless Podman or rootless Docker
- Wayland/PipeWire forwarding requires rootless Podman with bind-mount glob support

## Run from a checkout

~~~bash
git clone https://github.com/tanushgargjanuary-bot/DistroBridge.git
cd DistroBridge
./bin/distrobridge --help
./bin/distrobridge doctor
~~~

The launcher uses system Python directly. No virtual environment, pip install, or PYTHONPATH setup is required.

## Package inspection

Inspect Debian or RPM metadata without executing package scripts or extracting payloads onto the host:

~~~bash
./bin/distrobridge detect ./application.deb
./bin/distrobridge inspect ./application.deb
./bin/distrobridge compatibility ./application.deb
./bin/distrobridge inspect ./application.rpm
./bin/distrobridge compatibility ./application.rpm
~~~

RPM dependency metadata is evidence, not a guarantee of runtime compatibility. Fedora DNF performs final dependency resolution inside the Fedora environment.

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

Optional Wayland and PipeWire forwarding must be selected when the environment is created. DistroBridge validates and mounts only the requested Unix sockets; it never mounts the full host runtime directory:

~~~bash
./bin/distrobridge environment create debian-desktop --wayland --pipewire
~~~

Use either flag independently if only display or audio access is needed. This requires an active session with XDG_RUNTIME_DIR and the requested Wayland/PipeWire socket. Forwarding is Podman-only. Existing environments cannot be retrofitted; remove and recreate them to change settings. X11, PulseAudio sockets, DBus, portals, clipboard and GPU acceleration are not supported. A session restart can invalidate socket mounts; recreate the environment if DistroBridge reports a stale socket.

Install a package. DistroBridge asks for approval before pulling an image, creating/starting a container, updating APT, or installing the package:

~~~bash
./bin/distrobridge install ./application.deb
~~~

Use --yes only when explicitly approving those actions. After installation, DistroBridge reports executable candidates. Select the correct application executable and run it:

~~~bash
./bin/distrobridge run --environment debian-stable --command /usr/bin/example-app
~~~

## Fedora RPM workflow

RPM packages are installed only inside a dedicated rootless Podman Fedora userspace. Fedora 45 is the default image; pass `--image` to select another trusted Fedora image reference.

~~~bash
./bin/distrobridge fedora create fedora-apps
./bin/distrobridge fedora install ./application.rpm --environment fedora-apps

# Optional: expose only the requested host desktop/audio sockets
./bin/distrobridge fedora create fedora-desktop --wayland --pipewire
./bin/distrobridge fedora install ./application.rpm --environment fedora-desktop --wayland --pipewire
./bin/distrobridge apps register --id example --name "Example App" --backend container --environment fedora-apps --family fedora --executable /usr/bin/example-app --yes
./bin/distrobridge apps launch example
./bin/distrobridge apps desktop-install example --yes
./bin/distrobridge fedora remove fedora-apps
~~~

Each mutating command asks for approval. `--yes` explicitly approves the operation. RPM installation runs DNF inside Fedora; failed installation may leave partial DNF changes in that environment. Fedora environments support explicitly requested Wayland and PipeWire forwarding through rootless Podman; Docker remains unsupported. Forwarding validates the active host session and mounts only the selected sockets. Fedora applications can use the same registry, desktop entries and diagnostics as native and Debian applications.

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

The registry is stored at `$XDG_DATA_HOME/distrobridge/apps.json` (default `~/.local/share/distrobridge/apps.json`). Desktop entries are written to `$XDG_DATA_HOME/applications`; DistroBridge-owned icons and launcher wrappers live under `$XDG_DATA_HOME/distrobridge`. Registration, desktop integration and removal request approval; `--yes` explicitly approves. Debian and Fedora container apps use the same application registry, `apps launch` command and desktop-entry workflow. The direct `fedora run` command remains available for diagnostics and low-level use.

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

- Only rootless Podman or rootless Docker is accepted. Rootful daemons are rejected. Fedora/RPM workflows require rootless Podman.
- Containers are not privileged; all Linux capabilities are dropped by default and no-new-privileges is enabled.
- Managed containers have CPU, memory, swap and PID limits, private IPC/UTS namespaces, and an init process.
- Every container operation checks that the selected engine is rootless.
- No host root filesystem or broad host directory mounts are added.
- Debian environments use bridge networking for APT. Fedora environments use `slirp4netns` networking for DNF. Both are network-enabled environments, not offline sandboxes.
- Package inspection reads only the control archive. It does not extract or execute package payloads or maintainer scripts on the host.
- APT package installation runs inside Debian; DNF/RPM installation runs inside Fedora after explicit approval. RPM maintainer scripts execute inside the container, never on the host.
- Terminal-only execution uses container UID 65534. With explicit Wayland/PipeWire forwarding, UID 65534 is mapped to the host user inside the rootless user namespace and receives only the selected socket mounts. Applications can interact with those exposed services; this is not a hostile-code sandbox.
- Package-install temporary files are removed after the operation. A failed APT install may still leave partial package-manager changes; inspect dpkg state before retrying.

Containers are not a complete security boundary for hostile software. Do not run untrusted applications unless you accept the risks of executing them in a container.

## Known limitations

- Dependency expressions are parsed. Debian version constraints are compared against installed versions on Debian-family hosts using dpkg ordering; this checks only the version relation, not ABI compatibility. Arch package versions are not compared with Debian constraints. Full dependency satisfiability remains delegated to APT.
- ELF analysis resolves declared libraries through RPATH/RUNPATH, the linker cache and standard paths; checks library ELF class/machine and required non-weak symbol-version names against selected library definitions. It does not reproduce every loader search path, account for runtime `dlopen` calls, or reproduce the process `LD_LIBRARY_PATH` environment.
- The control archive parser supports gzip, xz, bzip2 and zstd-compressed control archives. Zstd support requires the host `zstd` executable; if it is unavailable, inspection reports the limitation rather than executing package content.
- Debian stable-slim and Fedora 45 are the supported managed userspaces. Other distributions and cross-architecture emulation are not supported.
- RPM inspection is bounded and read-only; Fedora installation is rootless-Podman-only. The RPM payload is copied into Fedora and installed by DNF; RPM maintainer scripts run inside that container, not on the host.
- GUI/audio support is limited to opt-in Wayland and PipeWire socket forwarding for Debian and Fedora rootless Podman environments. X11, PulseAudio socket forwarding, DBus, portals, clipboard and GPU acceleration are unsupported. A working socket does not guarantee that an application's toolkit dependencies are installed.
- Icons are supplied by the user in this phase; automatic icon extraction from Debian package payloads is not implemented.
- The application registry and desktop integration are user-scoped. Removing an app registration does not uninstall its package or delete its application artifact.
- Applications that need kernel modules, host drivers, privileged services, or special hardware access may not work in a container.
- The environment uses bridge networking for package installation and runtime.
- Application executable discovery is heuristic. Confirm the correct path before running it.

## Security policy

See [SECURITY.md](SECURITY.md) for the threat model, trust boundaries and private vulnerability-reporting process. Wayland socket access exposes the compositor session; PipeWire socket access exposes the audio service subject to its policy. Enable forwarding only for applications you trust. Rootless containers share the host kernel and are not a complete sandbox. Debian and Fedora environments currently have bridge networking for package installation and application runtime.

## Host acceptance

Run the maintainer acceptance harness after installing development dependencies (python3 -m pip install -e '.[dev]'):

~~~bash
./scripts/acceptance.sh
~~~

This reports host details, runs the test suite, and verifies user install/reinstall/uninstall. For real rootless-container and dummy-socket mount tests, opt in explicitly; it may download the Debian image and creates then removes temporary containers:

~~~bash
./scripts/acceptance.sh --real-container
./scripts/acceptance.sh --real-fedora
./scripts/acceptance.sh --real-fedora-desktop
~~~

For a real Arch Linux or Omarchy host, run the explicit read-only package-inventory check:

~~~bash
./scripts/acceptance.sh --arch-host
~~~

This verifies the host distribution identity and queries the installed package database with `pacman -Q`. The general harness also creates and removes a temporary user-install prefix. It does not install host packages, refresh repositories, create containers or modify desktop integration. This is host evidence; the Arch container CI job is not a substitute.

The Fedora acceptance test creates a temporary Fedora 45 container, builds a small local RPM, inspects it on the host, installs it through DNF, launches its executable as UID 65534, and removes the container. It requires rootless Podman and `slirp4netns`.

For an actual connection test against the active Wayland compositor and PipeWire server, use this only on a trusted, active desktop session. It installs client utilities in a temporary Debian container and exposes the requested sockets to that container:

~~~bash
./scripts/acceptance.sh --real-desktop
~~~

This Debian desktop test requires rootless Podman, network access, Wayland and PipeWire. For Fedora protocol testing, run `./scripts/acceptance.sh --real-fedora-desktop`; it creates a Fedora 45 environment, installs `wayland-utils` and `pipewire-utils`, then tests both host services. These real desktop tests are not run in standard CI. See [docs/COMPATIBILITY.md](docs/COMPATIBILITY.md) for the distinction between CI socket-mount coverage and real desktop protocol tests.

## Development

See [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) for the contributor workflow, module map, test commands and agent handoff guidance. Development dependencies are optional and are not runtime dependencies.

~~~bash
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[dev]'
PATH="$PWD/.venv/bin:$PATH" ./scripts/acceptance.sh
~~~

The acceptance script automatically uses `.venv/bin` when that directory exists. The runtime CLI remains standard-library-only.

## Project status and roadmap

Implemented milestones: foundation and CLI; native JAR/AppImage/ELF support; Debian and Fedora rootless-container workflows; RPM metadata inspection; evidence-based dependency analysis; application registry and desktop integration; diagnostics and repair; security hardening; and user-scoped installation/release automation.

Remaining before v1.0: real rootless-container acceptance on a maintainer host; manual Debian/Ubuntu and Fedora host acceptance; real Wayland/PipeWire protocol tests; real GUI/audio application smoke tests; and deeper runtime compatibility validation. Arch/Omarchy host inventory acceptance passed on 2026-12-04. See [docs/AGENT-HANDOFF.md](docs/AGENT-HANDOFF.md), [docs/COMPATIBILITY.md](docs/COMPATIBILITY.md), and [RELEASING.md](RELEASING.md).

## License

MIT. See LICENSE.
