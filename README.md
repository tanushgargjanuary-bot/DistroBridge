# DistroBridge

**An intelligent cross-distribution Linux application compatibility manager.**

DistroBridge aims to make Linux applications easier to run across distributions. It detects application formats, selects an execution strategy, manages compatibility environments and integrates applications into the desktop.

> **Status: early development.** The current release is a read-only foundation. It does not install packages or create containers yet.

## Phase 1 features

- Host distribution and architecture detection
- Read-only detection for Debian packages, Java archives, AppImages, RPMs, shell scripts and ELF binaries
- Host diagnostics for package managers, container runtimes, Distrobox and Java
- CLI scaffold, tests and CI

## Requirements

- Linux
- Python 3.10+
- pip

## Install from a checkout

```bash
git clone https://github.com/tanushgargjanuary-bot/DistroBridge.git
cd DistroBridge
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

## Usage

```bash
distrobridge --help
distrobridge version
distrobridge info
distrobridge detect ~/Downloads/application.deb
distrobridge doctor
```

All Phase 1 commands are read-only. Detection does not execute the inspected file.

## Roadmap

1. Foundation and CLI
2. Native application support (JAR, AppImage, ELF)
3. Debian compatibility through Distrobox
4. Dependency mapping and resolution
5. Desktop integration and application registry
6. Diagnostics and repair
7. Security, integration testing and hardening
8. v1.0 release

## Safety principles

- Never execute an untrusted installer during inspection.
- Never run package-manager operations without explicit user approval.
- Prefer native packages when they are demonstrably compatible.
- Use isolated containers when host dependency compatibility is uncertain.
- Show planned changes before making system changes.

## Development

```bash
pip install -e ".[dev]"
ruff check .
pytest
```

## License

MIT. See [LICENSE](LICENSE).
