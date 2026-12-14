#!/bin/sh
# Starts the PSVita toolkit window (the Linux and macOS counterpart of Launch_PSVita_Toolkit.bat).
exec python3 "$(dirname "$0")/psvita_gui.py" "$@"
