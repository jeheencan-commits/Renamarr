#!/usr/bin/env bash
# Renamerr installer for Linux Mint / Ubuntu / Debian.
# Run it with:  bash install.sh
set -euo pipefail

BRANCH="${RENAMERR_BRANCH:-main}"
REPO="https://github.com/jeheencan-commits/Renamerr"

echo "== 1/4  Installing helpers (you may be asked for your password) =="
sudo apt-get update -qq
sudo apt-get install -y -qq pipx ffmpeg curl >/dev/null

echo "== 2/4  Installing Renamerr =="
pipx ensurepath >/dev/null 2>&1 || true
pipx install --force "${REPO}/archive/refs/heads/${BRANCH}.zip"

echo "== 3/4  Adding Renamerr to your apps menu =="
mkdir -p "$HOME/.local/share/applications" "$HOME/.local/share/icons/hicolor/256x256/apps"
curl -fsSL "${REPO}/raw/${BRANCH}/packaging/linux/renamerr.png" \
  -o "$HOME/.local/share/icons/hicolor/256x256/apps/renamerr.png" || true
cat > "$HOME/.local/share/applications/renamerr.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=Renamerr
Comment=Rename movies, TV shows and audiobooks
Exec=$HOME/.local/bin/renamerr
Icon=renamerr
Terminal=false
Categories=Utility;AudioVideo;
DESKTOP
update-desktop-database "$HOME/.local/share/applications" >/dev/null 2>&1 || true

echo "== 4/4  Done! =="
"$HOME/.local/bin/renamerr" --version
echo "Open your apps menu and click Renamerr. It opens in your web browser."
