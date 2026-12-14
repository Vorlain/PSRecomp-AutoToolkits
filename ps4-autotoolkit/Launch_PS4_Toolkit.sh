#!/bin/sh
# Starts the PS4 toolkit window (the Linux and macOS counterpart of Launch_PS4_Toolkit.bat).
exec python3 "$(dirname "$0")/ps4_gui.py" "$@"
