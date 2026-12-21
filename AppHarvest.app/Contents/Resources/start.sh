#!/bin/bash
set -eu
umask 077
cd "$(dirname "$0")"
export PATH="/opt/homebrew/bin:/usr/local/bin:/Library/Frameworks/Python.framework/Versions/Current/bin:/usr/bin:/bin:/usr/sbin:/sbin"
unset PYTHONPATH PYTHONHOME
export PYTHONDONTWRITEBYTECODE=1 PYTHONNOUSERSITE=1 PYTHONUTF8=1
base="$HOME/Library/Application Support/AppHarvest"
mkdir -p "$base"
exec 2>"$base/Launch.log"
py="$base/env/bin/python"
if ! [ -x "$py" ]; then
  echo '{"startup":"Preparing the Python environment…"}'
  if ! python3 -c 'import sys; assert sys.version_info >= (3,10)' </dev/null; then
    echo '{"fatal":"Install Python 3.12 or newer from python.org, then reopen AppHarvest."}'
    exit 1
  fi
  python3 -m venv "$base/env" </dev/null
fi
if ! cmp -s requirements.txt "$base/installed.txt"; then
  echo '{"startup":"Installing required Python packages. The first launch needs an internet connection."}'
  "$py" -m pip install --disable-pip-version-check --no-input -r requirements.txt </dev/null >&2
  cp requirements.txt "$base/installed.txt"
fi
exec "$py" -B -u desktop.py
