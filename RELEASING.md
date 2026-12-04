# Release process

## Version policy

- `0.x`: interfaces and compatibility behavior may change between minor releases.
- `1.0.0`: only after the v1.0 acceptance criteria below are met.
- Use semantic versioning after 1.0. Tag releases as `vX.Y.Z` and keep `pyproject.toml` and `src/distrobridge/__init__.py` aligned.

## Release checklist

- [ ] CI passes on Python 3.10–3.13 (Ruff, tests, wheel build).
- [ ] User install and uninstall smoke tests pass.
- [ ] Release wheel and source distribution build successfully.
- [ ] SHA-256 checksums are generated.
- [ ] README commands and supported-platform claims match tested behavior.
- [ ] Known limitations and security boundaries are published.
- [ ] ./scripts/acceptance.sh passes on each release-candidate host.
- [ ] ./scripts/acceptance.sh --real-container passes on a real Linux host with rootless Podman or Docker.
- [ ] Fedora rootless Podman container lifecycle and package installation smoke tests pass in CI and on a maintainer host.
- [x] At least one Arch-based host is tested manually: Omarchy 4.5.0 host inventory and full acceptance passed on 2026-12-04; see docs/COMPATIBILITY.md.
- [ ] Debian/Ubuntu and Fedora hosts are tested manually; record exact distro, version, kernel, engine and results in docs/COMPATIBILITY.md.
- [ ] ./scripts/acceptance.sh --real-desktop passes on at least one real Wayland + PipeWire host with rootless Podman.
- [ ] ./scripts/acceptance.sh --real-fedora-desktop passes on at least one real Wayland + PipeWire host with rootless Podman.
- [ ] At least one real GUI application and one real PipeWire audio client are tested, not only protocol utilities.
- [ ] Fedora application registration, desktop launcher, diagnostics and removal pass the real Fedora integration workflow.
- [ ] No unresolved critical/high-severity security issues.
- [ ] Release notes describe breaking changes and migration steps.

## Publishing

Push a version tag such as `v0.10.0` after merging the matching version bump. The tagged-release workflow builds wheel and source archives, generates checksums, and publishes a GitHub Release. The workflow does not run privileged container tests.

## Current release gate

DistroBridge is not yet a v1.0 release. Wayland/PipeWire forwarding is implemented as an opt-in Podman feature for Debian and Fedora, but both real-host GUI/audio smoke tests are still required. Arch/Omarchy host inventory acceptance passed on 2026-12-04. Debian/Ubuntu and Fedora manual host acceptance, real rootless-container testing on a maintainer host, real Wayland/PipeWire protocol tests, real GUI/audio application tests and deeper compatibility validation remain outstanding. X11, PulseAudio, DBus, portals and GPU acceleration are unsupported. Rootless containers share the host kernel and are not a complete sandbox.
