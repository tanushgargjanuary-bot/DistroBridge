# Changelog

All notable changes to DistroBridge are documented here.

## [Unreleased]

### Added
- Support zstd-compressed Debian control archives through the optional host `zstd` executable.
- Add explicit `--arch-host` acceptance mode for Arch/Omarchy identity and read-only pacman inventory validation.
- Add dedicated Arch Linux userspace CI with live read-only pacman inventory verification.
- Expand `$ORIGIN` and `${ORIGIN}` in slash-containing ELF `DT_NEEDED` pathnames relative to the declaring executable or shared object; unsupported tokens remain unknown.
- ELF `DT_NEEDED` entries containing slashes are handled as pathnames; relative pathnames remain unknown when runtime working-directory context is unavailable.
- Validate non-weak symbol-version requirements throughout the bounded transitive ELF dependency graph, with a shared inspection time budget.
- Structured ELF preflight evidence for architecture, CPU ISA, interpreter, direct/transitive libraries and symbol-version checks in JSON compatibility output.
- Validate the requested ELF program interpreter's existence, ELF class, endianness and machine before recommending native execution.
- Bounded transitive ELF shared-library dependency traversal with cycle detection, missing-library reporting and conservative unknown states.
- ELF GNU property notes are inspected for x86-64-v2/v3/v4 requirements and compared with Linux host CPU flags; unsupported requirements are blocked because containers share the host CPU.
- ELF compatibility analysis now compares required non-weak shared-library symbol-version names with definitions exported by the selected host libraries; incomplete evidence remains unknown.
- Debian version constraints are evaluated with dpkg-compatible ordering against installed Debian-family package versions; Arch package versions remain un-compared and ABI compatibility remains explicitly unknown.
- Opt-in Wayland and PipeWire socket forwarding for rootless Fedora 45 environments.
- Fedora session identity labels, private runtime tmpfs, mapped unprivileged UID/GID, socket inode validation and stale-session detection.
- Fedora application launches now inherit validated `XDG_RUNTIME_DIR`, `WAYLAND_DISPLAY` and `PIPEWIRE_REMOTE` values only when the corresponding sockets are enabled.
- Real Fedora CI dummy-socket mount/ownership coverage and an opt-in real compositor/audio protocol acceptance mode.

### Fixed
- Normalize `$ORIGIN` and `${ORIGIN}` to absolute declaring-object directories in root and transitive ELF RPATH/RUNPATH processing, including relative executable inputs.

### Validation
- Record successful manual Omarchy 4.5.0 host acceptance: 219 passed, 17 skipped, dedicated Arch/Omarchy host test passed, and user install lifecycle passed.

### Security
- Fedora forwarding mounts only individually validated host sockets; the host runtime directory is never mounted.
- Session mismatch or stale sockets fail closed and require environment recreation.

## [0.10.0] - 2026-12-04

### Added
- Unified application registry records now carry a backward-compatible Debian/Fedora environment family.
- Container application registration detects the family from DistroBridge-owned environment labels.
- Unified application launch routes Fedora apps through the rootless Fedora backend and Debian apps through the Debian backend.
- Fedora application desktop entries, launchers, diagnostics and ownership-safe removal.
- Real Fedora CI now verifies the full RPM-to-desktop-launch workflow.

### Security
- Unknown or mismatched environment families fail closed; legacy unlabelled container records remain Debian by default.

## [0.9.0] - 2026-12-04

### Added
- Bounded, read-only RPM metadata inspection including dependencies, provides, conflicts and validated file paths.
- Rootless Podman Fedora 45 environments with DNF-based RPM installation and unprivileged application execution.
- Real Fedora container CI smoke test that builds a local RPM, inspects it on the host, installs it through DNF and executes its application.
- Environment family ownership labels and safeguards against cross-backend operations.
- Explicit `--real-fedora` maintainer acceptance mode.

### Limitations
- Fedora GUI/audio forwarding and unified application registry integration are not yet supported.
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
