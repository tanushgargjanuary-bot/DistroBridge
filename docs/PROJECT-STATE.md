# DistroBridge project state

**Product:** DistroBridge — cross-distribution Linux application compatibility manager  
**Current release line:** 0.10.0 preview  
**Default branch baseline:** `main` at `bd0fd8f825178ffc4afbd73ab839199720cafd0c` before Phase 25  
**Current work:** Phase 25 — ELF `DT_NEEDED` pathname semantics (`phase-25-elf-needed-path-semantics`)

## Implemented capabilities

- Read-only Debian and RPM package metadata inspection.
- Native, Debian userspace and Fedora userspace execution strategies with explicit mutation approvals.
- ELF architecture, byte-order, ABI class, CPU ISA, interpreter, direct/transitive dependency and symbol-version preflight.
- Bounded ELF dependency traversal with loader search-order and RPATH/RUNPATH inheritance modelling.
- Rootless Debian and Fedora container workflows, registry, desktop integration and diagnostics.

## Safety boundaries

- Inspection does not execute applications, package scripts or target libraries; it does not use `ldd`.
- Host package databases and libraries are not modified by compatibility analysis or container package installation.
- Containers share the host kernel and CPU; they do not provide missing CPU features, drivers or cross-architecture emulation.
- Incomplete or context-dependent evidence remains unknown.
- Arch/Omarchy manual host acceptance and real desktop protocol acceptance remain outstanding.

## Current change

Phase 25 treats slash-containing `DT_NEEDED` entries as pathnames. Absolute paths are checked exactly. Relative pathnames remain unknown because the eventual process working directory is not established by static inspection. Tests and CI are pending on the phase branch.

## Next actions

1. Complete Phase 25 unit and CI validation.
2. Merge only after reviewing the complete diff and test evidence.
3. Run the documented Arch/Omarchy host acceptance procedure and record exact results.
4. Continue loader-model coverage only where the dynamic-loader semantics can be represented conservatively.
