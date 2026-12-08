#!/bin/bash
# MONMINE installer for Mac and Linux (no git needed):
#   curl -fsSL https://monmine.vercel.app/install.sh | bash
# (same file as https://raw.githubusercontent.com/ArhaanDev24/MONMINE/HEAD/install.sh)
# Downloads the latest MONMINE into ~/MONMINE and starts the setup.
# Already installed? It updates MONMINE (keeping your settings) and opens it.
set -euo pipefail
REPO="${MONMINE_REPO:-ArhaanDev24/MONMINE}"
DEST="${MONMINE_DIR:-$HOME/MONMINE}"

say() { printf '\033[38;5;208m==>\033[0m %s\n' "$1"; }
case "$(uname -m)" in i386|i686|armv7*) echo "MONMINE needs a 64-bit computer."; exit 1 ;; esac
command -v curl >/dev/null || { echo "Please install curl first."; exit 1; }
command -v tar >/dev/null || { echo "Please install tar first."; exit 1; }

if [ -f "$DEST/lib/mm.py" ]; then
  say "Updating MONMINE in $DEST (your settings are kept)"
  update=1
else
  say "Downloading MONMINE into $DEST"
  update=0
fi
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
# HEAD = the repository's default branch
curl -fsSL "${MONMINE_ARCHIVE_URL:-https://github.com/$REPO/archive/HEAD.tar.gz}" | tar xz -C "$tmp"
src="$(find "$tmp" -mindepth 1 -maxdepth 1 -type d | head -n 1)"
[ -f "$src/lib/mm.py" ] || { echo "The download doesn't look like MONMINE."; exit 1; }
if [ "$update" = 1 ]; then
  # settings, the compiled miner, logs and git data stay as they are
  for item in "$src"/* "$src"/.[!.]*; do
    [ -e "$item" ] || continue
    case "$(basename "$item")" in monmine.conf|monmine.local.conf|build|run|logs|.git) continue ;; esac
    cp -R "$item" "$DEST/"
  done
  say "Updated"
else
  mkdir -p "$(dirname "$DEST")"
  mv "$src" "$DEST"
  say "Downloaded"
fi
rm -rf "$tmp"
say "From now on, just type: monmine   (after the setup)"
chmod +x "$DEST/monmine" "$DEST/bin/monmine" "$DEST/MONMINE.command" 2>/dev/null || true
# updated an installed PC: restart its background service so it runs the new version too
if [ "$update" = 1 ] && { [ -f /Library/LaunchDaemons/com.monmine.daemon.plist ] || [ -f /etc/systemd/system/monmine.service ]; }; then
  # only if it's running: a PC stopped with 'monmine stop' stays stopped
  say "Restarting MONMINE's background service if it runs (your password may be asked)"
  "$DEST/monmine" restart-if-running < /dev/tty || true
fi
# stdin is the curl pipe: give the setup the real keyboard
exec "$DEST/monmine" < /dev/tty
