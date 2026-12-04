# Changelog

All notable changes to DistroBridge are documented here.

## [Unreleased]

### Added
- Fedora applications can be registered in the existing XDG registry and launched through the unified `apps` commands.
- Fedora applications use the same DistroBridge-owned desktop entries and launcher wrappers as native and Debian applications.
- Read-only diagnostics validate Fedora environment ownership, rootless Podman availability, executable paths and container working directories.
- RPM installation output now provides a direct unified application registration command.
- Real Fedora CI integration covers RPM build, metadata inspection, DNF installation, unified registration, launch, desktop entry creation/removal and diagnostics.

### Security
- Fedora registration validates that the environment is DistroBridge-owned and the executable/working directory exists before recording the application.
- Container working directories are checked inside their actual userspace, not incorrectly against host paths.

## [0.9.0] - 2026-12-04

### Added
- Bounded, read-only RPM metadata inspection including dependencies, provides, conflicts and validated file paths.
- Rootless Podman Fedora 45 environments with DNF-based RPM installation and unprivileged application execution.
- Real Fedora container CI smoke test that builds a local RPM, inspects it on the host, installs it through DNF and executes its application.
- Environment family ownership labels and safeguards against cross-backend operations.
- Explicit `--real-fedora` maintainer acceptance mode.

### Limitations
- Fedora GUI/audio forwarding remains unsupported.
- Real Fedora host acceptance and arbitrary third-party RPM package acceptance remain pending.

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
