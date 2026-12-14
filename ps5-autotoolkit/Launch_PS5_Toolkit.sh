#!/bin/sh
# Starts the PS5 toolkit window (the Linux and macOS counterpart of Launch_PS5_Toolkit.bat).
exec python3 "$(dirname "$0")/ps5_gui.py" "$@"
