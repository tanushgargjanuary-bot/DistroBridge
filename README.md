# DistroBridge

**An intelligent cross-distribution Linux application compatibility manager.**

DistroBridge inspects Linux application artifacts and selects a native execution strategy when the host can support it. Container-based compatibility for foreign distribution packages is a later phase; this phase does not claim that every Linux binary is portable.

> **Status: early development.** Phase 2 adds read-only metadata inspection and native JAR, AppImage and ELF execution planning. Execution is always an explicit user command. No package installation, container creation, or automatic host modification occurs.

## Phase 2 capabilities

- Standard-library-only runtime CLI (argparse); no Typer or Rich runtime dependencies
- Java runtime discovery, version parsing, JAR manifest inspection and java -jar execution
- ELF class, endianness, machine, interpreter and shared-library metadata inspection via readelf
- AppImage signature checks and native execution planning
- Unified inspect → plan → explicit run pipeline
- Optional JSON config for Java paths and preferred Java major version
- Safe subprocess argument arrays; no shell invocation, ldd, or automatic privilege escalation

## Requirements

- Linux and Python 3.10+
- readelf (from binutils) recommended for ELF dependency inspection; inspection degrades explicitly when unavailable
- Java runtime only for running JAR applications

## Run from a checkout

~~~bash
git clone https://github.com/tanushgargjanuary-bot/DistroBridge.git
cd DistroBridge
./bin/distrobridge --help
./bin/distrobridge doctor
./bin/distrobridge detect ~/Downloads/application.jar
./bin/distrobridge inspect ~/Downloads/application.jar
./bin/distrobridge runtimes
./bin/distrobridge run --plan-only ~/Downloads/application.jar
./bin/distrobridge run ~/Downloads/application.jar
~~~

The launcher uses the system Python and repository source directly. No virtual environment, pip install, or PYTHONPATH setup is required. You can also run PYTHONPATH=src python3 -m distrobridge.

## Configuration

Optional configuration file: XDG_CONFIG_HOME/distrobridge/config.json, or ~/.config/distrobridge/config.json when XDG_CONFIG_HOME is unset.

~~~json
{
  "java_paths": ["/opt/jdk-21/bin/java"],
  "preferred_java_major": 21
}
~~~

The config is optional. Invalid config is reported rather than silently ignored. java_paths adds explicit runtime candidates; preferred_java_major selects that major when found.

## Safety model

- detect and inspect never execute the inspected file.
- ELF metadata uses readelf; DistroBridge deliberately does not use ldd on untrusted binaries.
- run is the explicit execution boundary. It never invokes a shell or uses sudo.
- DistroBridge does not silently install runtimes, change permissions, or modify host packages.
- Inspecting ELF dependencies is not proof of runtime compatibility. Library search paths, symbol versions, glibc, drivers and services can still cause failures.

## Development

~~~bash
python3 -m pip install -e '.[dev]'
ruff check .
pytest
~~~

Development tools are optional and are not runtime dependencies.

## Roadmap

1. Foundation and CLI
2. Native application support (JAR, AppImage, ELF) — current
3. Debian compatibility through Distrobox
4. Dependency mapping and resolution
5. Desktop integration and application registry
6. Diagnostics and repair
7. Security, integration testing and hardening
8. v1.0 release

## License

MIT. See LICENSE.
