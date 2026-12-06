#!/bin/bash
# One-line MONMINE installer for Mac and Linux (no git needed):
#   curl -fsSL https://raw.githubusercontent.com/ArhaanDev24/MONMINE/main/install.sh | bash
# Works when the GitHub repository is public. Installs into ~/MONMINE and starts setup.
set -euo pipefail
REPO="ArhaanDev24/MONMINE"
BRANCH="${MONMINE_BRANCH:-main}"
DEST="${MONMINE_DIR:-$HOME/MONMINE}"
if [ -d "$DEST/lib" ]; then
  echo "MONMINE is already in $DEST — starting it."
else
  echo "Downloading MONMINE into $DEST …"
  tmp="$(mktemp -d)"
  curl -fsSL "https://github.com/$REPO/archive/refs/heads/$BRANCH.tar.gz" | tar xz -C "$tmp"
  mv "$tmp"/*/ "$DEST"
  rm -rf "$tmp"
fi
chmod +x "$DEST/monmine" "$DEST/bin/monmine" "$DEST/MONMINE.command"
# stdin is the curl pipe: give the setup wizard the real keyboard
exec "$DEST/monmine" < /dev/tty
