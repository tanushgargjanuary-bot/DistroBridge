# DistroBridge work log

## 2026-12-04 — Phase 25: ELF DT_NEEDED pathname semantics

- **Goal:** Avoid searching RPATH/RUNPATH/cache directories for `DT_NEEDED` values that contain a slash.
- **Changes:** Absolute slash-containing dependencies are inspected at the exact path. Relative slash-containing dependencies remain unknown because runtime working-directory context is not established. Applied to direct and transitive dependencies; structured direct-library evidence reports the ambiguous case as unknown.
- **Tests added:** Absolute direct pathname resolution, relative direct pathname uncertainty, and relative transitive pathname uncertainty.
- **Documentation:** Updated architecture, compatibility and changelog records. Added project-state and work-log continuity records.
- **Validation:** Ruff, pytest on Python 3.10–3.13 and rootless Podman CI passed. No Arch/Omarchy host acceptance is claimed.
- **Next:** Review full diff, run Python 3.10–3.13 and rootless container CI, then merge if checks pass.

## 2026-12-04 — Phase 25 validation and merge

- **Result:** Merged as PR #25 after Ruff, pytest on Python 3.10–3.13 and rootless Podman CI passed.
- **Behavior:** Absolute slash-containing `DT_NEEDED` paths are checked exactly; relative paths remain unknown when working-directory context is unavailable.
- **Host acceptance:** Arch/Omarchy manual validation remains pending.

## 2026-12-04 — Phase 26: `$ORIGIN` in ELF dependency pathnames

- **Goal:** Resolve supported dynamic string tokens in slash-containing `DT_NEEDED` values without guessing runtime context.
- **Changes:** Expand `$ORIGIN` and `${ORIGIN}` relative to the declaring executable or shared object. Keep unsupported tokens such as `$LIB` and `$PLATFORM` unknown.
- **Tests added:** Direct `$ORIGIN`, transitive `${ORIGIN}`, and unsupported-token cases.
- **Validation:** Pending CI on the phase branch.
- **Next:** Run Ruff, Python 3.10–3.13 tests and rootless container CI; merge only after validation.
