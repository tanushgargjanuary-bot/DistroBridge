#!/bin/sh
# Maintainer acceptance harness. Run from any directory.
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
REAL_CONTAINER=0
REAL_DESKTOP=0
REAL_FEDORA=0
REAL_FEDORA_DESKTOP=0
REAL_ARCH_HOST=0
case "${1-}" in
  "") ;;
  --real-container) REAL_CONTAINER=1 ;;
  --real-desktop) REAL_CONTAINER=1; REAL_DESKTOP=1 ;;
  --real-fedora) REAL_FEDORA=1 ;;
  --real-fedora-desktop) REAL_FEDORA=1; REAL_FEDORA_DESKTOP=1 ;;
  --arch-host) REAL_ARCH_HOST=1 ;;
  -h|--help)
    printf '%s\n' "Usage: $0 [--arch-host|--real-container|--real-desktop|--real-fedora|--real-fedora-desktop]"
    printf '%s\n' "Runs host diagnostics, unit/integration tests, and user install smoke tests."
    printf '%s\n' "--real-container tests a real rootless Debian container and dummy session sockets."
    printf '%s\n' "--real-desktop connects a temporary container to active Wayland and PipeWire servers."
    printf '%s\n' "--real-fedora builds, inspects, installs and executes a local RPM inside a temporary Fedora 45 container."
    printf '%s\n' "--real-fedora-desktop connects Fedora Wayland/PipeWire clients to the active host session."
    printf '%s\n' "--arch-host validates Arch/Omarchy identity and the live read-only pacman inventory."
    exit 0
    ;;
  *) printf 'Unknown option: %s\n' "$1" >&2; exit 2 ;;
esac

cd "$ROOT"
# Prefer the repository virtual environment when present so acceptance works
# immediately after installing the documented development dependencies.
if [ -d "$ROOT/.venv/bin" ]; then
  PATH="$ROOT/.venv/bin:$PATH"
  export PATH
fi

for tool in python3 pytest; do
  if ! command -v "$tool" >/dev/null 2>&1; then
    printf 'Missing required tool: %s\n' "$tool" >&2
    printf '%s\n' "Install development dependencies with: python3 -m pip install -e '.[dev]'" >&2
    exit 2
  fi
done

if ! python3 -c 'import distrobridge' >/dev/null 2>&1; then
  printf '%s\n' "DistroBridge is not installed in this Python environment." >&2
  printf '%s\n' "Run: python3 -m pip install -e '.[dev]'" >&2
  exit 2
fi

printf '%s\n' "== Host =="
./bin/distrobridge --version
./bin/distrobridge info
./bin/distrobridge doctor --json

printf '%s\n' "== Test suite =="
python3 -m pytest -q

printf '%s\n' "== User installation =="
TMP_ROOT=$(mktemp -d "${TMPDIR:-/tmp}/distrobridge-acceptance.XXXXXX")
cleanup() {
  DISTROBRIDGE_PREFIX="$TMP_ROOT/prefix" sh ./uninstall.sh >/dev/null 2>&1 || true
  rm -rf "$TMP_ROOT"
}
trap cleanup EXIT HUP INT TERM
DISTROBRIDGE_PREFIX="$TMP_ROOT/prefix" sh ./install.sh
"$TMP_ROOT/prefix/bin/distrobridge" --version
"$TMP_ROOT/prefix/bin/distrobridge" doctor --json >/dev/null
DISTROBRIDGE_PREFIX="$TMP_ROOT/prefix" sh ./install.sh
DISTROBRIDGE_PREFIX="$TMP_ROOT/prefix" sh ./uninstall.sh
test ! -e "$TMP_ROOT/prefix/bin/distrobridge"
printf '%s\n' "User install/reinstall/uninstall: PASS"

if [ "$REAL_ARCH_HOST" -eq 1 ]; then
  printf '%s\n' "== Arch/Omarchy host acceptance (read-only package inventory) =="
  DISTROBRIDGE_ARCH_HOST_TESTS=1 python3 -m pytest -q tests/test_arch_host_integration.py
elif [ "$REAL_FEDORA_DESKTOP" -eq 1 ]; then
  printf '%s\n' "== Explicit real Fedora Wayland/PipeWire protocol test =="
  DISTROBRIDGE_REAL_FEDORA_DESKTOP_TESTS=1 python3 -m pytest -q tests/test_real_fedora_integration.py -k protocol_connections
elif [ "$REAL_FEDORA" -eq 1 ]; then
  printf '%s\n' "== Explicit real Fedora rootless-Podman package and socket-mount tests =="
  DISTROBRIDGE_REAL_FEDORA_TESTS=1 python3 -m pytest -q tests/test_real_fedora_integration.py
elif [ "$REAL_DESKTOP" -eq 1 ]; then
  printf '%s\n' "== Explicit real Wayland/PipeWire protocol test =="
  printf '%s\n' "A temporary Debian container will connect to the active desktop/audio services and install client utilities."
  DISTROBRIDGE_REAL_CONTAINER_TESTS=1 DISTROBRIDGE_REAL_DESKTOP_TESTS=1 python3 -m pytest -q tests/test_real_container_integration.py
elif [ "$REAL_CONTAINER" -eq 1 ]; then
  printf '%s\n' "== Explicit real rootless-container test =="
  DISTROBRIDGE_REAL_CONTAINER_TESTS=1 python3 -m pytest -q tests/test_real_container_integration.py
else
  printf '%s\n' "Real container lifecycle: NOT RUN (pass --real-container or --real-desktop to opt in)"
fi

printf '%s\n' "Acceptance harness: PASS"
