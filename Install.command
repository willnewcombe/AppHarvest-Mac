#!/bin/bash
# Personal installation, invoked once from a trusted GitHub checkout.
set -euo pipefail
umask 077
cd "$(dirname "$0")"
export PATH="/opt/homebrew/bin:/usr/local/bin:/Library/Frameworks/Python.framework/Versions/Current/bin:/usr/bin:/bin:/usr/sbin:/sbin"
unset PYTHONPATH PYTHONHOME
if [[ "$(uname -s)" != Darwin ]]; then
  echo "Run this installer on macOS 12 or later." >&2
  exit 1
fi
if ! /usr/bin/xcrun --find clang >/dev/null 2>&1; then
  echo "Install the Apple Command Line Tools with xcode-select --install, then retry." >&2
  exit 1
fi
if /usr/bin/pgrep -x -u "$(id -u)" AppHarvest >/dev/null; then
  echo "Quit AppHarvest with Command-Q and let any sync finish before installing." >&2
  exit 1
fi
py="$HOME/Library/Application Support/AppHarvest/env/bin/python"
if [[ ! -x "$py" ]]; then py=python3; fi
if ! "$py" -I -c 'import sys; sys.exit(sys.version_info < (3, 10))'; then
  echo "Install a current Python 3 from python.org and try again." >&2
  exit 1
fi
exec "$py" -E -s -B -u AppHarvest.app/Contents/Resources/updater.py --install
