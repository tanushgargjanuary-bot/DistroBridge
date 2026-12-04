# DistroBridge architecture

## Design goal

Run Linux applications from other distributions with the smallest possible compatibility layer. Prefer native execution only when inspected evidence supports it. Otherwise select a userspace container when it can solve the incompatibility. Never imply that a container can replace the host kernel, CPU instruction set, drivers or hardware.

## System boundaries

```text
CLI / user interface
        |
Artifact detection and format adapters
        |
Read-only inspection ---------------- Host facts
        |                              |
        +---------- Evidence model ----+
                         |
                 Compatibility policy
                         |
                 Execution plan
                         |
             Approval-gated execution
                    /        \
             Native host    Rootless backend
                            /          \
                         Debian       Fedora
                         APT          DNF
                            \          /
                         App registry
                    desktop / diagnostics
```

The diagram describes responsibility boundaries, not a requirement that every command traverse every component.

## Layers and ownership

| Layer | Main modules | Responsibility |
|---|---|---|
| Interface | `cli.py`, `__main__.py` | Parse commands, display reports and collect explicit approval |
| Detection | `detection.py` | Identify artifact formats; do not execute artifacts |
| Artifact adapters | `debian.py`, `rpm.py`, `inspection.py` | Parse package metadata and inspect ELF/JAR metadata |
| Host facts | `system.py`, `dependency_resolution.py` | Read distribution, architecture, installed package versions and CPU features |
| Evidence and policy | `dependency_resolution.py`, `compatibility.py` | Convert observations into explicit checks and conservative strategy decisions |
| Execution | `engine.py`, `backends.py`, `containers.py`, `fedora.py` | Plan and perform approved native or rootless-container operations |
| User integration | `registry.py`, `apps.py`, `desktop.py`, `app_diagnostics.py` | Register, launch, diagnose and safely remove DistroBridge-owned integration assets |

Inspection code must not import or invoke execution backends. Policy code consumes evidence and returns a plan; it must not install packages, create containers or mutate the host.

## Compatibility decision contract

The strategy is one of:

- `native`: the supported metadata checks completed without a known incompatibility.
- `container`: a compatible userspace may resolve a userspace dependency or interpreter mismatch. This is conditional; APT/DNF and runtime acceptance remain authoritative.
- `blocked`: the host cannot provide a required CPU architecture or declared CPU ISA level. A normal userspace container cannot fix this.
- `unknown`: evidence is missing, incomplete, unsupported or ambiguous. Unknown is never silently promoted to native.

ELF preflight exposes independent checks for architecture, CPU ISA, program interpreter, direct libraries, transitive libraries and symbol versions. Each check is `pass`, `fail`, `unknown` or `not_applicable`. The overall strategy is derived from the same single inspection result. Consumers should display both the decision and its evidence; they must not reinterpret a check as stronger proof than it provides.

### ELF loader inspection boundary

A `DT_NEEDED` value containing a slash is interpreted as a pathname by the dynamic loader. DistroBridge inspects absolute pathnames directly and does not apply library search directories to them. It expands `$ORIGIN` and `${ORIGIN}` relative to the executable or shared object declaring the dependency. Relative pathnames without a supported token and paths containing unsupported tokens remain unknown. This inspection remains metadata-only; it never loads the referenced library.

## Non-negotiable safety invariants

1. **Inspection is read-only.** Do not execute inspected applications, source package scripts, use `ldd` on untrusted binaries, or load target libraries.
2. **No implicit host repair.** Never run host package installation, repository refresh, privileged setup or host configuration changes as a side effect of compatibility analysis.
3. **Explicit mutation approval.** Container creation, package installation, environment removal and desktop integration require the existing approval flow.
4. **Rootless isolation by default.** Debian and Fedora package installation occurs inside their managed userspaces. Host package databases and host libraries remain untouched.
5. **Containers are not virtual machines.** They share the host kernel and CPU. They do not provide cross-architecture emulation, missing CPU instructions, kernel modules or host drivers.
6. **Fail closed on uncertainty.** Missing tool output, timeouts, size limits, unsupported metadata and incomplete dependency graphs remain unknown.
7. **Bound every parser and subprocess.** Apply explicit input, output, node, depth and time limits. Pass argument arrays; never interpolate untrusted paths into shell commands.
8. **Own only created assets.** Registry, launcher and desktop-entry removal must validate DistroBridge ownership before deleting files.

## Evidence quality and testing

Keep three evidence tiers distinct:

- **Unit tests:** parser edge cases, policy decisions, limits and failure behavior.
- **CI integration:** package build/install, rootless container lifecycle, registry and socket-mount behavior in controlled runners.
- **Host acceptance:** actual Arch/Omarchy and Debian/Fedora desktop sessions, drivers, GUI protocols and real third-party application behavior.

A passing unit test does not establish host compatibility. A passing container smoke test does not establish every third-party package or desktop application's compatibility. Record host, kernel, container engine and exact acceptance result in `docs/COMPATIBILITY.md`.

## Extension rules

When adding a compatibility signal:

1. Add a bounded, read-only inspector that returns typed evidence.
2. Add a policy check with explicit pass/fail/unknown semantics.
3. Define whether a container can actually repair the failure.
4. Add parser, strategy, incomplete-evidence and real-host tests where practical.
5. Document the evidence boundary and unsupported cases.
6. Keep execution and approval behavior separate from inspection and policy.

Do not add a new backend or a new boolean "compatible" shortcut when a typed evidence check can express the result more precisely.
