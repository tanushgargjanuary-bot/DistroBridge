# Development guide

## Prerequisites

- Linux
- Python 3.10 or newer
- Git
- `readelf` from binutils for full ELF dependency inspection
- Optional: rootless Podman or rootless Docker for Debian container workflows
- Optional: rootless Podman and `slirp4netns` for Fedora workflows

The runtime CLI has no third-party Python dependencies. Pytest and Ruff are development-only dependencies.

## Clone and set up

```bash
git clone https://github.com/tanushgargjanuary-bot/DistroBridge.git
cd DistroBridge
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[dev]'
```

Run the CLI directly without installing the development extra:

```bash
./bin/distrobridge --help
./bin/distrobridge doctor
```

## Verification

Activate the local development tools for each shell session:

```bash
export PATH="$PWD/.venv/bin:$PATH"
ruff check .
pytest
./scripts/acceptance.sh
```

Or run a single command from the repository root:

```bash
PATH="$PWD/.venv/bin:$PATH" ./scripts/acceptance.sh
```

The acceptance harness runs host diagnostics, the full test suite and a temporary user install/reinstall/uninstall check. It does not automatically run the opt-in real-container or desktop tests.

For Arch Linux and Omarchy, run:

```bash
PATH="$PWD/.venv/bin:$PATH" ./scripts/acceptance.sh --arch-host
```

This mode adds the explicitly gated Arch-family identity and read-only pacman inventory test. It does not create containers or mutate the host package database.

## Repository map

| Path | Responsibility |
|---|---|
| `src/distrobridge/cli.py` | CLI command parsing, dispatch and user-facing output |
| `detection.py` | Artifact type detection |
| `debian.py`, `rpm.py` | Debian/RPM package metadata adapters |
| `debian_versions.py` | Debian-compatible version comparison |
| `inspection.py` | ELF metadata, dependency graph and application artifact inspection |
| `runtimes.py` | Java runtime discovery |
| `system.py` | Host distribution, architecture and package-manager facts |
| `dependency_resolution.py` | Dependency evidence, host inventory and structured compatibility checks |
| `compatibility.py` | Compatibility strategy policy |
| `engine.py`, `backends.py` | Container engine detection and backend contracts |
| `containers.py` | Managed Debian rootless-container lifecycle and execution |
| `fedora.py` | Managed Fedora/DNF userspace lifecycle and execution |
| `registry.py`, `apps.py` | Persistent app records and app lifecycle commands |
| `desktop.py` | Desktop entries, launcher wrappers and owned icon files |
| `app_diagnostics.py`, `diagnostics.py` | App and host diagnostics/repair planning |
| `session.py` | Session identity and Wayland/PipeWire socket validation |
| `config.py` | User-scoped paths and configuration |

See [ARCHITECTURE.md](ARCHITECTURE.md) for dependency direction, safety boundaries and extension rules.

## Test layout

- `tests/test_*.py`: unit and mocked integration coverage.
- `tests/test_arch_container_integration.py`: live pacman inventory test inside the dedicated Arch CI container; gated by `DISTROBRIDGE_ARCH_CONTAINER_TESTS=1`.
- `tests/test_arch_host_integration.py`: real Arch-family host test; gated by `DISTROBRIDGE_ARCH_HOST_TESTS=1`.
- `tests/test_real_container_integration.py`: opt-in Debian rootless container and desktop socket tests.
- `tests/test_real_fedora_integration.py`: opt-in Fedora/DNF and desktop socket tests.

## Opt-in integration tests

Read the warnings in [COMPATIBILITY.md](COMPATIBILITY.md) before running:

```bash
./scripts/acceptance.sh --real-container
./scripts/acceptance.sh --real-fedora
./scripts/acceptance.sh --real-desktop
./scripts/acceptance.sh --real-fedora-desktop
```

These modes can download images, create/remove temporary containers, install test packages inside those containers and expose selected desktop/audio sockets. They are not equivalent to a read-only host inventory check.

## Change workflow

1. Check `git status`, current branch and recent commits.
2. Read [AGENTS.md](../AGENTS.md), [PROJECT-STATE.md](PROJECT-STATE.md) and relevant architecture/security documentation.
3. Create a focused branch from current `main`.
4. State the behavioral contract and expected proof before changing code.
5. Add tests for success, failure, incomplete evidence and side-effect boundaries as relevant.
6. Run Ruff, targeted tests and the full suite for shared behavior.
7. Update the README, compatibility matrix, work log and project state if the change affects behavior or support claims.
8. Open a PR and report observed CI. Do not merge or publish without explicit owner approval.

## Style and design constraints

- Preserve Python 3.10 compatibility.
- Keep runtime dependencies at zero unless a dependency is justified and approved.
- Prefer typed evidence over broad boolean compatibility flags.
- Use conservative unknown states where evidence is incomplete.
- Keep package inspection read-only and bounded.
- Separate policy/planning from execution.
- Require explicit approval for operations that mutate containers, package state, app registrations or desktop files.
- Preserve ownership markers and existing user data.
