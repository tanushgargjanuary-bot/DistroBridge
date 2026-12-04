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
| Rootless Debian container lifecycle | Opt-in test exists; not run in standard CI | Must be run on target host | Unverified until recorded |
| Debian/Ubuntu host | Ubuntu CI runner only | Manual acceptance not recorded | Unverified |
| Arch/Omarchy host | No Arch CI job | Manual acceptance not recorded | Unverified |
| Wayland forwarding | Opt-in socket validation/mounting implemented; no real desktop CI | Real-host GUI smoke test pending | Implemented; host-unverified |
| PipeWire forwarding | Opt-in socket validation/mounting implemented; no real audio CI | Real-host audio smoke test pending | Implemented; host-unverified |
| X11 / PulseAudio / DBus / portals | Not implemented | Not tested | Unsupported |
| Cross-architecture emulation | Not implemented | Not tested | Unsupported |

## Host acceptance procedure

On each target host:

1. Install DistroBridge development dependencies from the repository instructions.
2. Run ./scripts/acceptance.sh.
3. Run ./scripts/acceptance.sh --real-container on a host with a configured rootless Podman or Docker engine. This may download debian:stable-slim and creates/removes a temporary test container.
4. Record distribution name/version, kernel, Python version, container engine/version, and exact pass/fail output below.
5. Repeat after a clean install and after upgrading an existing user installation.

## Host result log

No manually verified Arch/Omarchy or Debian/Ubuntu host results are currently recorded. Do not change this statement until actual output has been reviewed.

| Host | Distribution/version | Kernel | Engine/version | Acceptance result | Date |
|---|---|---|---|---|---|
| Arch/Omarchy | Not tested | — | — | Pending | — |
| Debian/Ubuntu | Not tested (CI runner is not a manual host acceptance) | — | — | Pending | — |

## Support boundaries

- Debian stable-slim is the only managed container userspace currently provided.
- Rootless Podman is preferred; rootless Docker is a fallback.
- Containers share the host kernel and are not a complete security boundary.
- Native ELF checks do not prove symbol-version compatibility, runtime dlopen behavior, or every environment-dependent library requirement.
- Package-name mappings are candidates, not ABI proof.
- Wayland and PipeWire forwarding require rootless Podman and explicit environment-creation flags. A real-host GUI/audio smoke test is still required before v1.0. X11, PulseAudio, DBus, portals, clipboard and GPU acceleration are unsupported.
