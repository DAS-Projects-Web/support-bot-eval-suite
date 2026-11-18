#!/usr/bin/env bash
# Wrap the PyInstaller output (dist/SupportBotEval/) into a single portable AppImage.
# Usage: python packaging/build.py && bash packaging/appimage.sh
set -euo pipefail
cd "$(dirname "$0")/.."
APPDIR=build/AppDir
rm -rf "$APPDIR" && mkdir -p "$APPDIR/usr/bin"
cp -r dist/SupportBotEval/. "$APPDIR/usr/bin/"
cp packaging/icon.png "$APPDIR/supportboteval.png"
cat > "$APPDIR/supportboteval.desktop" <<'DESK'
[Desktop Entry]
Type=Application
Name=Support Bot Eval Suite
Comment=Test an AI support bot against 80 realistic customer messages
Exec=SupportBotEval
Icon=supportboteval
Categories=Development;
Terminal=false
DESK
cat > "$APPDIR/AppRun" <<'RUN'
#!/bin/sh
HERE="$(dirname "$(readlink -f "$0")")"
exec "$HERE/usr/bin/SupportBotEval" "$@"
RUN
chmod +x "$APPDIR/AppRun"
TOOL=build/appimagetool
if [ ! -x "$TOOL" ]; then
  curl -fsSL -o "$TOOL" https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-x86_64.AppImage
  chmod +x "$TOOL"
fi
ARCH=x86_64 "$TOOL" --appimage-extract-and-run "$APPDIR" dist/SupportBotEval-x86_64.AppImage
echo "Built dist/SupportBotEval-x86_64.AppImage"
