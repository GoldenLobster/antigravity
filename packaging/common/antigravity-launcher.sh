#!/bin/sh
# System-wide launcher for Google Antigravity (/opt/google-antigravity)
# Managed by Linux Antigravity (https://github.com/linux-antigravity/linux-antigravity)
set -eu

INSTALL_DIR="/opt/google-antigravity"
EXECUTABLE="${INSTALL_DIR}/@EXECUTABLE_RELPATH@"

if [ ! -x "${EXECUTABLE}" ]; then
    echo "Error: Google Antigravity executable not found at ${EXECUTABLE}" >&2
    exit 1
fi

# Prevent Antigravity's built-in electron-updater from assuming an AppImage install
# if launched from an environment where APPIMAGE is already exported.
unset APPIMAGE

# Default to automatic Wayland/X11 Ozone platform selection unless overridden.
if [ -z "${ELECTRON_OZONE_PLATFORM_HINT:-}" ]; then
    export ELECTRON_OZONE_PLATFORM_HINT="auto"
fi

# Support optional user flags in $XDG_CONFIG_HOME/antigravity-flags.conf
CONFIG_HOME="${XDG_CONFIG_HOME:-${HOME}/.config}"
FLAGS_FILE="${CONFIG_HOME}/antigravity-flags.conf"

if [ -f "${FLAGS_FILE}" ]; then
    # Read non-empty, non-comment lines into positional arguments
    set -- $(grep -v '^[[:space:]]*#' "${FLAGS_FILE}" | grep -v '^[[:space:]]*$' || true) "$@"
fi

exec "${EXECUTABLE}" "$@"
