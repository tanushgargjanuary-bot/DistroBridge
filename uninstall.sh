#!/bin/sh
set -eu

PREFIX=${DISTROBRIDGE_PREFIX:-"$HOME/.local"}
if [ ! -d "$PREFIX" ]; then
    echo "DistroBridge user installation not found."
    exit 0
fi
PREFIX=$(CDPATH= cd -- "$PREFIX" && pwd)
LIB_DIR="$PREFIX/lib/distrobridge"
BIN_FILE="$PREFIX/bin/distrobridge"
MARKER="$LIB_DIR/.distrobridge-install"

if [ -L "$LIB_DIR" ] || [ -L "$BIN_FILE" ]; then
    echo "Refusing to remove symlinked installation paths." >&2
    exit 1
fi
if [ -e "$LIB_DIR" ]; then
    if [ ! -f "$MARKER" ]; then
        echo "Refusing to remove a directory without DistroBridge ownership marker." >&2
        exit 1
    fi
    rm -rf "$LIB_DIR"
fi
if [ -e "$BIN_FILE" ]; then
    if ! grep -q '^# DistroBridge-managed$' "$BIN_FILE"; then
        echo "Refusing to remove an unrelated command: $BIN_FILE" >&2
        exit 1
    fi
    rm -f "$BIN_FILE"
fi
echo "Removed DistroBridge user installation from $PREFIX"
