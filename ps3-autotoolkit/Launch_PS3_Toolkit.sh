#!/bin/sh
# Starts the PS3 Auto-Toolkit GUI (the Linux and macOS counterpart of Launch_PS3_Toolkit.bat).
exec python3 "$(dirname "$0")/ps3_gui.py" "$@"
