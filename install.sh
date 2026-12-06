#!/bin/bash
# MONMINE installer for Mac and Linux (no git needed):
#   curl -fsSL https://monmine.vercel.app/install.sh | bash
# (same file as https://raw.githubusercontent.com/ArhaanDev24/MONMINE/HEAD/install.sh)
# Downloads the latest MONMINE into ~/MONMINE and starts the setup.
# Already installed? It just opens MONMINE (which offers updates by itself).
set -euo pipefail
REPO="${MONMINE_REPO:-ArhaanDev24/MONMINE}"
DEST="${MONMINE_DIR:-$HOME/MONMINE}"

say() { printf '\033[38;5;208m==>\033[0m %s\n' "$1"; }
case "$(uname -m)" in i386|i686|armv7*) echo "MONMINE needs a 64-bit computer."; exit 1 ;; esac
command -v curl >/dev/null || { echo "Please install curl first."; exit 1; }
command -v tar >/dev/null || { echo "Please install tar first."; exit 1; }

if [ -f "$DEST/lib/mm.py" ]; then
  say "MONMINE is already installed in $DEST: opening it"
else
  say "Downloading MONMINE into $DEST"
  tmp="$(mktemp -d)"
  trap 'rm -rf "$tmp"' EXIT
  # HEAD = the repository's default branch
  curl -fsSL "https://github.com/$REPO/archive/HEAD.tar.gz" | tar xz -C "$tmp"
  mkdir -p "$(dirname "$DEST")"
  mv "$tmp"/*/ "$DEST"
  say "Downloaded"
fi
chmod +x "$DEST/monmine" "$DEST/bin/monmine" "$DEST/MONMINE.command" 2>/dev/null || true
# stdin is the curl pipe: give the setup the real keyboard
exec "$DEST/monmine" < /dev/tty
