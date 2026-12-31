#!/bin/sh
D="$HOME/Library/Application Support/Harbor"
R="$(cd "$(dirname "$0")/../Resources" && pwd)"
V="$D/venv/bin/python"
mkdir -p "$D"
xattr -dr com.apple.quarantine "$R/python" 2>/dev/null
if ! "$V" -c 'import webview' 2>/dev/null; then
  osascript -e 'display dialog "Setting up Harbor for the first time. The window opens in a minute or two." with title "Harbor" buttons {"OK"} giving up after 20' &
  for p in "$R/python/bin/python3" /Library/Frameworks/Python.framework/Versions/Current/bin/python3 /opt/homebrew/bin/python3 /usr/local/bin/python3; do
    "$p" -c 'import sys;sys.exit(sys.version_info<(3,10))' 2>/dev/null && break
  done
  { "$p" -m venv --clear "$D/venv" && "$V" -m pip install pywebview; } >"$D/setup.log" 2>&1 ||
    { osascript -e 'display alert "Harbor setup failed" message "Check your internet and that Python 3.10 or newer is installed."'; exit 1; }
fi
exec "$V" "$R/app.py"
