#!/bin/sh
# Starts the PSP toolkit window (the Linux and macOS counterpart of Launch_PSP_Toolkit.bat).
exec python3 "$(dirname "$0")/psp_gui.py" "$@"
