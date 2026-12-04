# Changelog

All notable changes to DistroBridge are documented here.

## [0.8.0] - 2026-12-04

### Added
- Bounded, read-only RPM metadata inspection with dependency, provides and conflict metadata.
- Rootless Podman Fedora 45 environments with DNF-based RPM installation and unprivileged application execution.
- Automated real Fedora container CI smoke test that installs and executes the `hello` package.
- An explicit --real-desktop acceptance mode that connects disposable Debian clients to the active Wayland compositor and PipeWire server.
- Explicit, opt-in Wayland and PipeWire Unix-socket forwarding for rootless Podman environments.
- Host session/socket validation, private container runtime directories, mapped unprivileged UID execution, and stale-socket detection.
- Real rootless Podman CI coverage for Debian container lifecycle and dummy GUI/audio socket mounts.
- User-scoped installation and uninstall scripts that do not require pip or a virtual environment.
- CI acceptance checks for installation, CLI startup, and uninstall.
- Automated tagged-release workflow for wheel, source distribution, and checksums.
- Explicit supported-platform and compatibility-boundary documentation.
- Release checklist and versioning policy.

### Security
- Installer refuses to overwrite unrelated launchers or unmarked installation directories.
- Uninstaller removes only paths carrying DistroBridge ownership markers.
