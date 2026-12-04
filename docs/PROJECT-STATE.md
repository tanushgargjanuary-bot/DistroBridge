# DistroBridge project state

**Product:** DistroBridge — cross-distribution Linux application compatibility manager  
**Release line:** `0.10.0` preview  
**Status:** Feature work paused; repository stabilized for handoff  
**Snapshot date:** 2026-12-04  
**Implementation baseline:** `b7d0d1375ab2d1edb4b7e8f95f0f8cb69c909bc8`  
**Handoff merge:** `2d513fcfa9b388cf37bf1a8a15d32bc7f1aa96a9` (PR #30)  
**Post-merge CI:** run [#47334340942](https://github.com/tanushgargjanuary-bot/DistroBridge/actions/runs/47334340942), all six jobs passed  
**Open issues / pull requests at snapshot:** None

## Current verified state

- Main-branch CI for the implementation baseline passed (GitHub Actions run [#47327129324](https://github.com/tanushgargjanuary-bot/DistroBridge/actions/runs/47327129324)).
- Agent handoff and repository stabilization were merged in PR #30; post-merge CI passed all six jobs (run [#47334340942](https://github.com/tanushgargjanuary-bot/DistroBridge/actions/runs/47334340942)).
- Actual Omarchy host acceptance passed on 2026-12-04.
- Host: Omarchy 4.5.0; kernel `7.2.15-4-omarchy`; architecture `x86_64`; Python `3.14.8`.
- Host diagnostics identified Omarchy correctly and returned an empty findings list.
- Full test suite: **219 passed, 17 skipped**. The separately gated Arch/Omarchy host integration test: **1 passed**.
- User install, launch, reinstall and uninstall smoke checks passed.
- No host package installation, repository refresh, privileged operation or container creation was part of the Arch/Omarchy acceptance run.

See [COMPATIBILITY.md](COMPATIBILITY.md) for the evidence record and its limits.

## Implemented capabilities

- Read-only Debian `.deb` and RPM metadata inspection; no package payload extraction or maintainer-script execution on the host.
- Native, Debian userspace and Fedora userspace strategy planning with `native`, `container`, `blocked` and `unknown` outcomes.
- ELF architecture, byte-order, ABI class, GNU x86-64 ISA, interpreter, direct/transitive dependency and symbol-version preflight.
- Bounded ELF dependency traversal with modeled RPATH/RUNPATH search behavior and supported `$ORIGIN` expansion.
- Debian dependency parsing and Debian version ordering; Arch package versions are not compared to Debian version predicates.
- Rootless Debian and Fedora container workflows, with APT/DNF installs inside managed userspaces and explicit mutation approval.
- Unified application registry, native/Debian/Fedora launch routing, DistroBridge-owned desktop integration, diagnostics and limited repair.
- Opt-in Wayland/PipeWire socket forwarding for Debian and Fedora rootless Podman environments.
- User-scoped installer/uninstaller and CI release artifact workflow.
- Arch userspace CI plus an explicit read-only Arch/Omarchy host acceptance mode.

## Important limitations

- Omarchy acceptance proves OS identification, read-only pacman inventory, general test suite and user install lifecycle. It does **not** prove rootless Podman operation, Fedora workflows, Wayland/PipeWire protocol forwarding or arbitrary third-party application compatibility on Omarchy.
- Debian/Ubuntu and Fedora manual host acceptance are not recorded.
- Real Wayland/PipeWire protocol tests and real GUI/audio application tests are not recorded.
- Containers share the host kernel and CPU. They do not supply missing CPU features, kernel modules, drivers or cross-architecture emulation.
- ELF metadata analysis approximates the dynamic loader; `dlopen`, all environment-dependent behavior and every loader rule are not modeled.
- DistroBridge is a preview, not a v1.0 release or a hostile-code sandbox.

## Next work, only if development resumes

1. Run `./scripts/acceptance.sh --real-container` on a trusted Omarchy host with rootless Podman or Docker. This may download an image and creates/removes temporary containers.
2. Run `./scripts/acceptance.sh --real-fedora` on a host with rootless Podman and `slirp4netns`. This downloads Fedora 45, installs a test RPM inside a temporary container, runs it and removes the container.
3. Run `./scripts/acceptance.sh --real-desktop` and `./scripts/acceptance.sh --real-fedora-desktop` only on a trusted active Wayland + PipeWire session; these expose selected session sockets to temporary containers and install test utilities there.
4. Record Debian/Ubuntu and Fedora manual host results.
5. Address only concrete failures or clearly evidenced compatibility gaps; avoid speculative feature expansion.

## Handoff reading order

1. [Agent handoff](AGENT-HANDOFF.md) — current state, first actions and unresolved work.
2. [Development guide](DEVELOPMENT.md) — setup, tests, module map and contribution workflow.
3. [Architecture](ARCHITECTURE.md) — module boundaries and invariants.
4. [Compatibility matrix](COMPATIBILITY.md) — what is and is not verified.
5. [Security policy](../SECURITY.md) — threat model and safe behavior.
6. [Release process](../RELEASING.md) — v1.0 and publishing gates.
