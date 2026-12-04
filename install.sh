#!/bin/sh
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
PREFIX=${DISTROBRIDGE_PREFIX:-"$HOME/.local"}
mkdir -p "$PREFIX/lib" "$PREFIX/bin"
PREFIX=$(CDPATH= cd -- "$PREFIX" && pwd)
LIB_DIR="$PREFIX/lib/distrobridge"
BIN_FILE="$PREFIX/bin/distrobridge"
MARKER="$LIB_DIR/.distrobridge-install"

if [ -L "$LIB_DIR" ]; then
    echo "Refusing to replace a symlinked installation: $LIB_DIR" >&2
    exit 1
fi
if [ -e "$LIB_DIR" ] && [ ! -f "$MARKER" ]; then
    echo "Refusing to replace an installation without DistroBridge ownership marker: $LIB_DIR" >&2
    exit 1
fi
if [ -L "$BIN_FILE" ]; then
    echo "Refusing to replace a symlinked launcher: $BIN_FILE" >&2
    exit 1
fi
if [ -e "$BIN_FILE" ] && ! grep -q '^# DistroBridge-managed$' "$BIN_FILE"; then
    echo "Refusing to replace an unrelated command: $BIN_FILE" >&2
    exit 1
fi

STAGE=$(mktemp -d "$PREFIX/lib/.distrobridge-stage.XXXXXX")
LAUNCHER_TMP="$PREFIX/bin/.distrobridge-launcher.$$"
BACKUP="$PREFIX/lib/.distrobridge-backup.$$"
cleanup() {
    rm -rf "$STAGE"
    rm -f "$LAUNCHER_TMP"
}
trap cleanup EXIT HUP INT TERM

mkdir -p "$STAGE/src"
cp -R "$ROOT/src/distrobridge" "$STAGE/src/"
printf '%s\n' "DistroBridge managed installation" > "$STAGE/.distrobridge-install"
cat > "$LAUNCHER_TMP" <<'LAUNCHER'
#!/bin/sh
# DistroBridge-managed
set -eu
PREFIX=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
PACKAGE_ROOT="$PREFIX/lib/distrobridge/src"
exec python3 -c 'import sys; sys.path.insert(0, sys.argv.pop(1)); from distrobridge.cli import main; raise SystemExit(main())' "$PACKAGE_ROOT" "$@"
LAUNCHER
chmod 755 "$LAUNCHER_TMP"

if [ -e "$LIB_DIR" ]; then
    mv "$LIB_DIR" "$BACKUP"
fi
if ! mv "$STAGE" "$LIB_DIR"; then
    if [ -e "$BACKUP" ]; then mv "$BACKUP" "$LIB_DIR"; fi
    echo "Could not activate the new DistroBridge installation." >&2
    exit 1
fi
if ! mv -f "$LAUNCHER_TMP" "$BIN_FILE"; then
    rm -rf "$LIB_DIR"
    if [ -e "$BACKUP" ]; then mv "$BACKUP" "$LIB_DIR"; fi
    echo "Could not install the DistroBridge launcher." >&2
    exit 1
fi
rm -rf "$BACKUP"
trap - EXIT HUP INT TERM
echo "Installed DistroBridge to $PREFIX"
echo "Ensure $PREFIX/bin is in PATH, then run: distrobridge --version"
