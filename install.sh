#!/usr/bin/env bash
# Renamarr installer for Linux Mint / Ubuntu / Debian.
# Run it with:  bash install.sh
set -euo pipefail

BRANCH="${RENAMARR_BRANCH:-main}"
REPO="https://github.com/jeheencan-commits/Renamarr"

echo "== 1/4  Installing helpers (you may be asked for your password) =="
sudo apt-get update -qq
sudo apt-get install -y -qq pipx ffmpeg curl >/dev/null

echo "== 2/4  Installing Renamarr =="
pipx ensurepath >/dev/null 2>&1 || true
# Remove the older "Renamerr" spelling if it was installed before.
pipx uninstall renamerr >/dev/null 2>&1 || true
rm -f "$HOME/.local/share/applications/renamerr.desktop"
# Close Renamarr if it is still running, so the new version is the one you see.
pkill -f "pipx/venvs/renam" >/dev/null 2>&1 || true
pipx install --force "${REPO}/archive/refs/heads/${BRANCH}.zip"

echo "== 3/4  Adding Renamarr to your apps menu =="
ICON_DIR="$HOME/.local/share/icons/hicolor/256x256/apps"
mkdir -p "$HOME/.local/share/applications" "$ICON_DIR"
# The icon comes with the app itself, so no download is needed.
cp "$("$HOME/.local/bin/renamarr" --icon-path)" "$ICON_DIR/renamarr.png" || echo "  (could not copy the icon; the menu may show a plain icon)"
cat > "$HOME/.local/share/applications/renamarr.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=Renamarr
Comment=Rename movies, TV shows and audiobooks
Exec=$HOME/.local/bin/renamarr
Icon=$ICON_DIR/renamarr.png
Terminal=false
Categories=Utility;AudioVideo;
DESKTOP
update-desktop-database "$HOME/.local/share/applications" >/dev/null 2>&1 || true
gtk-update-icon-cache -f -t "$HOME/.local/share/icons/hicolor" >/dev/null 2>&1 || true

echo "== 4/4  Done! =="
"$HOME/.local/bin/renamarr" --version
echo "Open your apps menu and click Renamarr. It opens in your web browser."
