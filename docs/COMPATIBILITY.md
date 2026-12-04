# Compatibility and validation matrix

This document separates implemented code paths from environments that have actually been tested. A feature existing in the code is not evidence that it works on every Linux distribution.

## Current evidence

| Area | Automated evidence | Real-host evidence | Status |
|---|---|---|---|
| Python CLI | CI on Python 3.10–3.13, ubuntu-latest | Not equivalent to every distro | CI-covered |
| User installer/uninstaller | CI install, launch, reinstall and uninstall smoke test | Host acceptance harness available | CI-covered |
| Native ELF inspection | Unit tests and mocked integration tests | No broad distro matrix recorded | Partial |
| AppImage/JAR inspection and execution | Unit tests | Depends on host runtime/libraries | Partial |
| Debian .deb metadata inspection | Unit tests for archive/control parsing | No arbitrary-package acceptance claim | Partial |
| RPM metadata inspection | Bounded parser tests for headers, dependency arrays and malformed inputs | No arbitrary-package acceptance claim | CI-covered |
| Fedora rootless container lifecycle | Dedicated Ubuntu CI Podman test builds a local RPM, inspects it, installs it through DNF and executes its app | Manual host acceptance pending | CI-covered; host-pending |
| Fedora registry and desktop launch | Real Fedora CI registers an installed RPM app, creates its desktop entry, executes the generated launcher and removes only owned assets | Manual desktop session acceptance pending | CI-covered; host-pending |
| Fedora Wayland/PipeWire socket mounts | Real rootless Podman Fedora CI mounts dummy sockets, checks inode identity and mapped ownership | Real Fedora compositor/audio protocol test pending | Mount CI-covered; protocol host-pending |
| Fedora RPM installation | DNF package installation tested in real Fedora container; local RPM copy/install covered by unit mocks | Arbitrary third-party RPM acceptance pending | Partial |
| Rootless Debian container lifecycle | Dedicated Ubuntu CI job passed with rootless Podman | Manual target-host acceptance still pending | CI-covered; host-pending |
| Debian/Ubuntu host | Ubuntu CI runner with rootless Podman lifecycle and socket-mount tests | Manual acceptance not recorded | CI-covered; manual host-pending |
| Arch Linux userspace | Dedicated Arch container CI runs full lint/tests and queries the live pacman database | Does not validate the host kernel, Omarchy customizations, desktop session or host container engine | Userspace CI-covered; host-unverified |
| Wayland forwarding | Ubuntu CI mounted a dummy Unix socket with rootless Podman and verified mapped ownership; no compositor protocol test | Real-host GUI smoke test pending | Mount CI-covered; GUI host-pending |
| PipeWire forwarding | Ubuntu CI mounted a dummy Unix socket with rootless Podman and verified mapped ownership; no audio protocol test | Real-host audio smoke test pending | Mount CI-covered; audio host-pending |
| X11 / PulseAudio / DBus / portals | Not implemented | Not tested | Unsupported |
| Cross-architecture emulation | Not implemented | Not tested | Unsupported |

## ELF dependency path handling

A `DT_NEEDED` entry containing a slash is a pathname, not a library name to search through RPATH, RUNPATH, the linker cache or standard library directories. Absolute paths are inspected exactly as declared. The `$ORIGIN` and `${ORIGIN}` tokens are expanded relative to the absolute directory of the executable or shared object that declares the dependency. Relative slash-containing paths without a supported token, and paths containing unsupported dynamic tokens such as `$LIB` or `$PLATFORM`, remain unknown. The same rule applies to transitive dependencies. `$ORIGIN` in RPATH/RUNPATH entries is also expanded against the absolute declaring-object directory, even when DistroBridge was given a relative executable path. Secure-execution token restrictions and all loader-specific edge cases are not fully modelled.

## Host acceptance procedure

On each target host:

1. Install DistroBridge development dependencies from the repository instructions.
2. On Arch Linux or Omarchy, run ./scripts/acceptance.sh --arch-host to verify the actual host identity and live read-only pacman inventory. This does not install packages or create containers.
3. Run ./scripts/acceptance.sh.
3. Run ./scripts/acceptance.sh --real-container on a host with rootless Podman or Docker. This may download debian:stable-slim and creates/removes temporary test containers.
4. Run ./scripts/acceptance.sh --real-fedora on a host with rootless Podman. This downloads Fedora 45, installs `hello` with DNF, executes it as an unprivileged user and removes the container.
5. On an active Wayland + PipeWire desktop with rootless Podman and network access, run ./scripts/acceptance.sh --real-desktop for Debian and ./scripts/acceptance.sh --real-fedora-desktop for Fedora. These install client utilities in disposable containers and test real protocol connections.
7. Record distribution name/version, kernel, Python version, container engine/version, and exact pass/fail output below.
8. Repeat after a clean install and after upgrading an existing user installation.

## Host result log

Automated evidence: Ubuntu GitHub Actions runner passed the real rootless Podman Debian lifecycle and dummy Wayland/PipeWire socket-mount tests for both Debian and Fedora environments. These tests validate mount and UID behavior, not an actual compositor or audio stream. No manually verified Arch/Omarchy or Debian/Ubuntu host results are currently recorded. The real desktop protocol harness is available but has not yet been run on a maintainer host.

| Host | Distribution/version | Kernel | Engine/version | Acceptance result | Date |
|---|---|---|---|---|---|
| Arch/Omarchy | Not tested | — | — | Pending | — |
| Debian/Ubuntu | Not tested (CI runner is not a manual host acceptance) | — | — | Pending | — |

## Support boundaries

ELF inspection compares each resolved dependency's required non-weak symbol-version names with the definitions exported by the selected host library file. A missing required version recommends a compatible userspace; incomplete `readelf` evidence remains unknown. This check does not prove symbol-level function compatibility or reproduce every dynamic-loader search rule.

Debian version relations are evaluated with dpkg-compatible ordering only when the host inventory comes from `dpkg-query`. This verifies the declared version predicate, not binary ABI compatibility. Arch/pacman versions are never compared directly with Debian package versions.

- Debian stable-slim and Fedora 45 are the managed container userspaces.
- Rootless Podman plus `slirp4netns` is required for Fedora; rootless Docker is supported only for Debian.
- Containers share the host kernel and are not a complete security boundary.
- Native ELF checks do not prove symbol-version compatibility, runtime dlopen behavior, or every environment-dependent library requirement.
- Debian dependency version predicates can be checked against Debian-family host package versions; this does not prove ABI compatibility or complete dependency satisfiability. Arch package versions remain unknown against Debian predicates.
- Package-name mappings are candidates, not ABI proof.
- Wayland and PipeWire forwarding require rootless Podman and explicit environment-creation flags for Debian and Fedora. Real-host GUI/audio smoke tests are still required before v1.0. X11, PulseAudio, DBus, portals, clipboard and GPU acceleration are unsupported.


## CPU instruction-set compatibility

ELF GNU property notes declaring x86-64-v2, v3 or v4 requirements are compared with effective flags exposed by Linux `/proc/cpuinfo`. A missing required feature blocks native execution. A Debian/Fedora userspace container shares the host CPU and cannot repair an unsupported instruction-set requirement. Missing CPU evidence remains unknown; this check applies only to x86-64 GNU property declarations.


## Transitive ELF dependency closure

ELF inspection walks declared `DT_NEEDED` dependencies of resolved shared libraries using bounded `readelf -d` calls. It deduplicates cycles and limits traversal to 256 library nodes and eight dependency levels. Missing transitive libraries recommend an isolated userspace; incomplete evidence remains unknown. This is a conservative approximation, not a complete reimplementation of the dynamic loader: `LD_LIBRARY_PATH`, secure-execution rules, audit modules, dlopen and every RPATH/RUNPATH inheritance case are not modeled.


## ELF program interpreter

For dynamically linked ELF executables, the requested `PT_INTERP` path is checked for existence and its ELF class, endianness and machine are compared with the application. A missing or incompatible interpreter recommends a matching userspace; unreadable metadata remains unknown. This does not prove the interpreter's runtime behavior or its own complete dependency closure.


## Structured ELF preflight output

The ELF strategy report exposes separate checks for architecture, CPU ISA, program interpreter, direct libraries, transitive libraries and symbol versions. Each check uses `pass`, `fail`, `unknown` or `not_applicable`. The overall strategy remains conservative: unknown evidence cannot be promoted to a native recommendation. These check statuses describe inspected metadata, not a guarantee of successful application execution.


Transitive library symbol-version requirements are also compared with the selected dependency's exported version definitions. The traversal has a 30-second budget in addition to per-command timeouts and graph-size limits. Missing versions recommend a compatible userspace; incomplete evidence remains unknown.

## ELF loader search-path fidelity

The metadata resolver now follows these modeled precedence rules for declared DT_NEEDED entries:

- DT_RUNPATH supersedes DT_RPATH on the same ELF object.
- An object's DT_RUNPATH is used for its direct dependencies only; it is not propagated to grandchildren.
- DT_RPATH is propagated through the inspected dependency chain when that object has no DT_RUNPATH.
- The modeled filesystem search then checks the linker cache and standard library directories.

This remains an approximation, not a reproduction of the glibc dynamic loader. LD_LIBRARY_PATH, secure-execution behavior, loader namespaces, hardware-capability directories, audit modules, dlopen, and distribution-specific linker configuration are not fully modeled. A resolved metadata graph is not proof that the application will load successfully at runtime. When these conditions matter, use the matching userspace and validate with an approved runtime test.
