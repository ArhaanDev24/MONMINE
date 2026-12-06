#!/bin/bash
# Double-click me in Finder to start MONMINE (opens in Terminal).
# First time: right-click → Open, then click Open (macOS asks once for downloaded files).
cd "$(dirname "$0")" || exit 1
chmod +x monmine bin/monmine 2>/dev/null
./monmine
echo
read -r -n 1 -p "Press any key to close this window…"
