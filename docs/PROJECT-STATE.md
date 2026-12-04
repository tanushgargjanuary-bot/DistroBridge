# DistroBridge project state

**Product:** DistroBridge — cross-distribution Linux application compatibility manager  
**Current release line:** 0.10.0 preview  
**Default branch baseline:** `main` at `8ad1e02e9afdc437828367dc8f905cfda1f12e1d` before Phase 29  
**Current work:** Phase 29 — explicit Arch/Omarchy host acceptance harness (`phase-29-arch-host-acceptance`)

## Implemented capabilities

- Read-only Debian and RPM package metadata inspection.
- Native, Debian userspace and Fedora userspace execution strategies with explicit mutation approvals.
- ELF architecture, byte-order, ABI class, CPU ISA, interpreter, direct/transitive dependency and symbol-version preflight.
- Bounded ELF dependency traversal with loader search-order, RPATH/RUNPATH inheritance and conservative `DT_NEEDED` pathname handling.
- Rootless Debian and Fedora container workflows, registry, desktop integration and diagnostics.
- Arch Linux userspace CI with live pacman inventory verification.
- Explicit `--arch-host` acceptance mode for real Arch/Omarchy hosts; it queries pacman read-only and records no host mutation.

## Safety boundaries

- Inspection does not execute applications, package scripts or target libraries; it does not use `ldd`.
- Host package databases and libraries are not modified by compatibility analysis or container package installation.
- Containers share the host kernel and CPU; they do not provide missing CPU features, drivers or cross-architecture emulation.
- Incomplete or context-dependent evidence remains unknown.
- Arch/Omarchy manual host acceptance and real desktop protocol acceptance remain outstanding.

## Current change

Phase 25 is merged and CI-validated: slash-containing `DT_NEEDED` entries are treated as pathnames; absolute paths are checked exactly and relative paths remain unknown when runtime working-directory context is unavailable. Phase 26 is merged and CI-validated: `$ORIGIN`/`${ORIGIN}` expansion is supported in slash-containing `DT_NEEDED` pathnames. Phase 27 is merged and CI-validated: ORIGIN expansion in root and transitive RPATH/RUNPATH entries is normalized to absolute declaring-object directories, including when the inspected executable path is relative. Phase 28 is CI-validated: the Arch Linux userspace job runs the full suite and verifies the live pacman database. The change also moves unsafe container working-directory validation ahead of all engine calls. Phase 29 adds an explicit `--arch-host` command for the actual host; it remains unrun until a maintainer executes it on Omarchy.

## Next actions

1. Run `./scripts/acceptance.sh --arch-host` on the actual Omarchy host and record exact results.
2. Validate rootless Podman on the actual host, separately from disposable CI containers.
3. Test real Wayland/PipeWire protocol forwarding on an active desktop session.
4. Continue compatibility work only where metadata evidence supports a conservative decision.
