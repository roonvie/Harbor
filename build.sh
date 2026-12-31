#!/bin/sh
# Builds Harbor.app with Python inside (Apple Silicon). Needs uv.
set -e
A=Harbor.app/Contents
rm -rf Harbor.app && mkdir -p $A/MacOS $A/Resources
cp src/Info.plist $A/
cp src/launcher.sh $A/MacOS/Harbor && chmod +x $A/MacOS/Harbor
cp src/app.py src/ui.html src/icon.icns icon.png $A/Resources/
export UV_PYTHON_INSTALL_DIR="$PWD/.python"
uv python install 3.13
P=$(uv python find --managed-python 3.13)
cp -R "$(cd "$(dirname "$P")/.." && pwd -P)" $A/Resources/python
# check that the bundled Python can install and import what the app needs
$A/Resources/python/bin/python3 -m venv /tmp/check
/tmp/check/bin/pip install -q pywebview "yt-dlp[default,curl-cffi]" gallery-dl
/tmp/check/bin/python -c "import webview, yt_dlp, gallery_dl"
ditto -c -k --keepParent Harbor.app Harbor-mac.zip
