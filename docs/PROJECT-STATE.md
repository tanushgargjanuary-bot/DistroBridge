# DistroBridge project state

**Product:** DistroBridge — cross-distribution Linux application compatibility manager  
**Current release line:** 0.10.0 preview  
**Default branch baseline:** `main` at `232463b4e2dff4b2019a878a3ea0e1347c55e19f` before Phase 26  
**Current work:** Phase 26 — `$ORIGIN` in ELF `DT_NEEDED` pathnames (`phase-26-needed-origin-tokens`)

## Implemented capabilities

- Read-only Debian and RPM package metadata inspection.
- Native, Debian userspace and Fedora userspace execution strategies with explicit mutation approvals.
- ELF architecture, byte-order, ABI class, CPU ISA, interpreter, direct/transitive dependency and symbol-version preflight.
- Bounded ELF dependency traversal with loader search-order, RPATH/RUNPATH inheritance and conservative `DT_NEEDED` pathname handling.
- Rootless Debian and Fedora container workflows, registry, desktop integration and diagnostics.

## Safety boundaries

- Inspection does not execute applications, package scripts or target libraries; it does not use `ldd`.
- Host package databases and libraries are not modified by compatibility analysis or container package installation.
- Containers share the host kernel and CPU; they do not provide missing CPU features, drivers or cross-architecture emulation.
- Incomplete or context-dependent evidence remains unknown.
- Arch/Omarchy manual host acceptance and real desktop protocol acceptance remain outstanding.

## Current change

Phase 25 is merged and CI-validated: slash-containing `DT_NEEDED` entries are treated as pathnames; absolute paths are checked exactly and relative paths remain unknown when runtime working-directory context is unavailable. Phase 26 adds `$ORIGIN`/`${ORIGIN}` expansion relative to the declaring ELF object. Phase 26 tests and CI are pending.

## Next actions

1. Complete Phase 26 unit and CI validation.
2. Merge only after reviewing the complete diff and test evidence.
3. Run the documented Arch/Omarchy host acceptance procedure and record exact results.
4. Continue loader-model coverage only where the dynamic-loader semantics can be represented conservatively.
