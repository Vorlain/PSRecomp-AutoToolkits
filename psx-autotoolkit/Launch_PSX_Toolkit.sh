#!/bin/sh
# Starts the PSX toolkit window (the Linux and macOS counterpart of Launch_PSX_Toolkit.bat).
exec python3 "$(dirname "$0")/psx_gui.py" "$@"
