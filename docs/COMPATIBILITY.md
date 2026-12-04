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
| Fedora Wayland/PipeWire socket forwarding | Ubuntu CI mounts individual dummy sockets into rootless Fedora and verifies mapped UID/environment access | Real compositor/audio protocol test pending | Mount CI-covered; protocol host-pending |
| Fedora RPM installation | DNF package installation tested in real Fedora container; local RPM copy/install covered by unit mocks | Arbitrary third-party RPM acceptance pending | Partial |
| Rootless Debian container lifecycle | Dedicated Ubuntu CI job passed with rootless Podman | Manual target-host acceptance still pending | CI-covered; host-pending |
| Debian/Ubuntu host | Ubuntu CI runner with rootless Podman lifecycle and socket-mount tests | Manual acceptance not recorded | CI-covered; manual host-pending |
| Arch/Omarchy host | No Arch CI job | Manual acceptance not recorded | Unverified |
| Wayland forwarding | Ubuntu CI mounted a dummy Unix socket with rootless Podman and verified mapped ownership; no compositor protocol test | Real-host GUI smoke test pending | Mount CI-covered; GUI host-pending |
| PipeWire forwarding | Ubuntu CI mounted a dummy Unix socket with rootless Podman and verified mapped ownership; no audio protocol test | Real-host audio smoke test pending | Mount CI-covered; audio host-pending |
| X11 / PulseAudio / DBus / portals | Not implemented | Not tested | Unsupported |
| Cross-architecture emulation | Not implemented | Not tested | Unsupported |

## Host acceptance procedure

On each target host:

1. Install DistroBridge development dependencies from the repository instructions.
2. Run ./scripts/acceptance.sh.
3. Run ./scripts/acceptance.sh --real-container on a host with rootless Podman or Docker. This may download debian:stable-slim and creates/removes temporary test containers.
4. Run ./scripts/acceptance.sh --real-fedora on a host with rootless Podman. This downloads Fedora 45, installs `hello` with DNF, executes it as an unprivileged user and removes the container.
5. On an active Wayland + PipeWire desktop with rootless Podman and network access, run ./scripts/acceptance.sh --real-desktop. This installs Wayland/PipeWire client utilities in disposable Debian and Fedora containers and tests real protocol connections.
6. Record distribution name/version, kernel, Python version, container engine/version, and exact pass/fail output below.
7. Repeat after a clean install and after upgrading an existing user installation.

## Host result log

Automated evidence: Ubuntu GitHub Actions runner passed the real rootless Podman Debian and Fedora lifecycles plus dummy Wayland/PipeWire socket-mount tests. These tests validate mount and UID behavior, not an actual compositor or audio stream. No manually verified Arch/Omarchy or Debian/Ubuntu host results are currently recorded. The real desktop protocol harness is available but has not yet been run on a maintainer host.

| Host | Distribution/version | Kernel | Engine/version | Acceptance result | Date |
|---|---|---|---|---|---|
| Arch/Omarchy | Not tested | — | — | Pending | — |
| Debian/Ubuntu | Not tested (CI runner is not a manual host acceptance) | — | — | Pending | — |

## Support boundaries

- Debian stable-slim and Fedora 45 are the managed container userspaces.
- Rootless Podman plus `slirp4netns` is required for Fedora; rootless Docker is supported only for Debian.
- Containers share the host kernel and are not a complete security boundary.
- Native ELF checks do not prove symbol-version compatibility, runtime dlopen behavior, or every environment-dependent library requirement.
- Package-name mappings are candidates, not ABI proof.
- Debian and Fedora Wayland/PipeWire forwarding require rootless Podman and explicit environment-creation flags. A real-host GUI/audio smoke test is still required before v1.0. X11, PulseAudio, DBus, portals, clipboard and GPU acceleration are unsupported.
