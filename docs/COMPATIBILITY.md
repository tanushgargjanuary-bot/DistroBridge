# Compatibility and validation matrix

This document distinguishes implemented behavior, automated CI evidence and actual host acceptance. A passing unit test or container test does not prove compatibility with every Linux distribution or third-party application.

## Current evidence

| Area | Automated evidence | Real-host evidence | Status |
|---|---|---|---|
| Python CLI | CI on Python 3.10–3.13; maintainer host suite on Python 3.14.8 | Omarchy 4.5.0 | Host-tested for general CLI and test suite |
| User installer/uninstaller | CI install, launch, reinstall and uninstall smoke test | Omarchy acceptance harness passed | Host-tested |
| Native ELF inspection | Parser, strategy and failure-path unit tests | No broad third-party application matrix | Partial |
| AppImage/JAR inspection and execution | Unit tests | Depends on host runtime and application libraries | Partial |
| Debian .deb metadata inspection | Unit tests for archive/control parsing | No arbitrary-package acceptance claim | Partial |
| Zstd Debian control archives | Unit tests; optional host `zstd` executable | Not separately exercised in Omarchy acceptance | Implemented; host zstd path unverified |
| RPM metadata inspection | Bounded parser tests for headers, dependencies and malformed input | No arbitrary-package acceptance claim | CI/unit-covered |
| Fedora rootless container lifecycle | Ubuntu CI with rootless Podman builds a local RPM, installs through DNF and executes it | No maintainer-host Fedora acceptance recorded | CI-covered; host-pending |
| Fedora registry and desktop launch | Real Fedora CI registers an RPM app, launches generated desktop entry and removes owned assets | No manual Fedora desktop acceptance recorded | CI-covered; host-pending |
| Rootless Debian container lifecycle | Dedicated Ubuntu CI job passed with rootless Podman | Not run on the recorded Omarchy host | CI-covered; host-pending |
| Debian/Ubuntu host | Ubuntu CI runner with rootless Podman lifecycle and socket-mount tests | Manual host acceptance not recorded | CI-covered; host-pending |
| Arch Linux userspace | Dedicated Arch container CI runs lint/tests and queries pacman inventory | Does not validate Omarchy host kernel/session/engine | Userspace CI-covered |
| Arch/Omarchy host inventory | Gated host test validates OS family and read-only pacman inventory | Omarchy 4.5.0, kernel 7.2.15-4-omarchy, x86_64, Python 3.14.8; doctor findings empty; 1 host test passed | **Host acceptance passed** |
| Full maintainer acceptance on Omarchy | CI covers Python 3.10–3.13 and Arch userspace separately | 219 passed, 17 skipped; user install/reinstall/uninstall passed | **Host acceptance passed** |
| Wayland/PipeWire socket mounts | Ubuntu CI mounts dummy sockets and checks inode/ownership behavior | Real protocol connection not tested | Mount CI-covered; protocol pending |
| Real GUI/audio application | No end-to-end third-party GUI/audio acceptance in standard CI | Not recorded | Pending |
| X11 / PulseAudio / DBus / portals | Not implemented | Not tested | Unsupported |
| Cross-architecture emulation | Not implemented | Not tested | Unsupported |

## Recorded manual host acceptance

| Field | Result |
|---|---|
| Date | 2026-12-04 |
| Distribution | Omarchy 4.5.0 (`ID=omarchy`) |
| Kernel | `7.2.15-4-omarchy` |
| Architecture | `x86_64` |
| Python | `3.14.8` |
| DistroBridge | `0.10.0` |
| Host diagnostics | Correct distribution detection; `findings: []` |
| General test suite | 219 passed, 17 skipped |
| Explicit Arch/Omarchy host test | 1 passed |
| User install lifecycle | Install, launch, reinstall and uninstall passed |
| Acceptance harness | PASS |
| Container engine | Not tested in this run |
| Wayland/PipeWire protocol | Not tested in this run |

The run used `./scripts/acceptance.sh --arch-host`. The harness reports host information, runs the full test suite, verifies a temporary user-scoped installation lifecycle, and then runs the explicitly gated host inventory test. The host test checks Arch-family identity and queries pacman read-only. It does not install host packages, refresh repositories, create containers or change desktop integration. The 17 skips in the Omarchy full-suite run break down as follows:

| Skipped tests | Count | Reason |
|---|---:|---|
| Arch userspace integration | 1 | Reserved for the dedicated Arch Linux CI container |
| Arch/Omarchy host integration in the general suite | 1 | Explicitly gated; run separately by `--arch-host`, where it passed |
| Debian version parity cases | 9 | `dpkg` is not installed on Omarchy; Arch package versions are intentionally not compared with Debian package version constraints |
| Real Debian container checks | 2 | Require the opt-in `DISTROBRIDGE_REAL_CONTAINER_TESTS=1` mode |
| Real Debian desktop protocol check | 1 | Requires the opt-in `DISTROBRIDGE_REAL_DESKTOP_TESTS=1` mode |
| Real Fedora container check | 1 | Requires the opt-in `DISTROBRIDGE_REAL_FEDORA_TESTS=1` mode |
| Real Fedora desktop protocol checks | 2 | Require the opt-in `DISTROBRIDGE_REAL_FEDORA_DESKTOP_TESTS=1` mode |
| **Total** | **17** | |

The dedicated host test was then executed and passed separately. The skipped real-container and desktop tests were not attempted.

## Host acceptance procedure

For a local development environment:

1. Create a virtual environment and install development dependencies:
   ```bash
   python3 -m venv .venv
   .venv/bin/python -m pip install -e '.[dev]'
   ```
2. Run the general acceptance harness:
   ```bash
   PATH="$PWD/.venv/bin:$PATH" ./scripts/acceptance.sh
   ```
3. On Arch Linux or Omarchy, run:
   ```bash
   PATH="$PWD/.venv/bin:$PATH" ./scripts/acceptance.sh --arch-host
   ```
4. For opt-in container and desktop tests, read the side-effect notes below before running them.

## Opt-in integration test side effects

- `--real-container`: may download `debian:stable-slim`; creates and removes temporary rootless containers.
- `--real-fedora`: may download Fedora 45; creates a temporary rootless Podman container, builds/installs a local test RPM with DNF, runs its executable and removes the container. Requires `slirp4netns`.
- `--real-desktop`: installs test client utilities in a temporary Debian container and exposes the selected Wayland/PipeWire sockets to it. Requires a trusted active desktop session, rootless Podman and network access.
- `--real-fedora-desktop`: performs the corresponding Fedora protocol test; requires a trusted active desktop session, rootless Podman and network access.

These modes are opt-in and are not part of the read-only `--arch-host` check. A real socket test gives the temporary application access to the corresponding user session service. Only run these tests when you trust the test image and understand the exposure.

## ELF dependency path handling

A `DT_NEEDED` entry containing a slash is a pathname, not a library name to search through RPATH, RUNPATH, the linker cache or standard library directories. Absolute paths are inspected exactly as declared. The `$ORIGIN` and `${ORIGIN}` tokens are expanded relative to the absolute directory of the executable or shared object that declares the dependency. Relative slash-containing paths without a supported token, and paths containing unsupported dynamic tokens such as `$LIB` or `$PLATFORM`, remain unknown. The same rule applies to transitive dependencies. Secure-execution token restrictions and all loader-specific edge cases are not fully modelled.

## Compatibility decision boundaries

- `native`: supported metadata checks found no known incompatibility; this is not a runtime guarantee.
- `container`: a matching userspace may resolve a userspace dependency/interpreter mismatch; APT/DNF and runtime acceptance remain authoritative.
- `blocked`: the host cannot satisfy an architecture or declared CPU ISA requirement. A normal userspace container cannot fix this.
- `unknown`: evidence is missing, incomplete, unsupported or ambiguous. Unknown must never be promoted to native.

ELF inspection compares each resolved dependency's required non-weak symbol-version names with the definitions exported by the selected library file. Missing required versions can recommend a compatible userspace; incomplete evidence remains unknown. This does not prove symbol-level function compatibility.

Debian version relations use dpkg-compatible ordering only when the host inventory comes from `dpkg-query`. This verifies the declared version predicate, not binary ABI compatibility. Arch/pacman versions are never compared directly with Debian package version constraints. Package-name mappings are candidates, not ABI proof.

## Supported userspaces and security boundaries

- Debian stable-slim and Fedora 45 are the managed container userspaces.
- Rootless Podman plus `slirp4netns` is required for Fedora; rootless Docker is supported only for Debian.
- Containers share the host kernel and CPU; they are not virtual machines or complete hostile-code sandboxes.
- Native ELF checks do not prove runtime `dlopen` behavior or every environment-dependent library requirement.
- ELF dependency traversal is bounded (256 nodes, eight levels and a shared time budget) and models selected RPATH/RUNPATH rules. It does not reproduce every glibc loader behavior, `LD_LIBRARY_PATH`, secure-execution rules, namespaces, audit modules, hardware-capability directories or distribution-specific linker configuration.
- Wayland and PipeWire forwarding requires rootless Podman and explicit environment-creation flags for Debian and Fedora. X11, PulseAudio, DBus, portals, clipboard and GPU acceleration are unsupported.
- Applications needing kernel modules, host drivers, privileged services or special hardware access may not work in a container.
