# DistroBridge project state

**Product:** DistroBridge — cross-distribution Linux application compatibility manager  
**Current release line:** 0.10.0 preview  
**Default branch baseline:** `main` at `7c44cb559b61823e7ceec2aec55cfc2dc76348de` before Phase 28  
**Current work:** Phase 28 — Arch Linux userspace CI (`phase-28-arch-userspace-ci`)

## Implemented capabilities

- Read-only Debian and RPM package metadata inspection.
- Native, Debian userspace and Fedora userspace execution strategies with explicit mutation approvals.
- ELF architecture, byte-order, ABI class, CPU ISA, interpreter, direct/transitive dependency and symbol-version preflight.
- Bounded ELF dependency traversal with loader search-order, RPATH/RUNPATH inheritance and conservative `DT_NEEDED` pathname handling.
- Rootless Debian and Fedora container workflows, registry, desktop integration and diagnostics.
- Arch Linux userspace CI with live pacman inventory verification; actual Arch/Omarchy host acceptance remains separate.

## Safety boundaries

- Inspection does not execute applications, package scripts or target libraries; it does not use `ldd`.
- Host package databases and libraries are not modified by compatibility analysis or container package installation.
- Containers share the host kernel and CPU; they do not provide missing CPU features, drivers or cross-architecture emulation.
- Incomplete or context-dependent evidence remains unknown.
- Arch/Omarchy manual host acceptance and real desktop protocol acceptance remain outstanding.

## Current change

Phase 25 is merged and CI-validated: slash-containing `DT_NEEDED` entries are treated as pathnames; absolute paths are checked exactly and relative paths remain unknown when runtime working-directory context is unavailable. Phase 26 is merged and CI-validated: `$ORIGIN`/`${ORIGIN}` expansion is supported in slash-containing `DT_NEEDED` pathnames. Phase 27 is merged and CI-validated: ORIGIN expansion in root and transitive RPATH/RUNPATH entries is normalized to absolute declaring-object directories, including when the inspected executable path is relative. Phase 28 adds Arch Linux userspace CI and live pacman inventory verification. It does not substitute for Omarchy host acceptance.

## Next actions

1. Complete Phase 28 Arch userspace CI validation.
2. Merge only after reviewing the complete diff and test evidence.
3. Run the documented Arch/Omarchy host acceptance procedure and record exact results.
4. Continue loader-model coverage only where the dynamic-loader semantics can be represented conservatively.
