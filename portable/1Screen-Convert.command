#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
# 1Screen Convert for macOS: opens the application. Nothing is installed.
# Python is looked up in this order: $OSC_PYTHON, then python3.12, python3.13, python3 on the PATH.
# Python 3.12 or later with Tk is required (python.org installers include Tk). Exit code 9: incomplete setup.
DIR="$(cd "$(dirname "$0")" && pwd)"
PY=""
ok() { "$1" -c "import sys; sys.exit(0 if sys.version_info >= (3, 12) else 1)" >/dev/null 2>&1; }
if [ -n "$OSC_PYTHON" ] && [ -x "$OSC_PYTHON" ] && ok "$OSC_PYTHON"; then PY="$OSC_PYTHON"; fi
if [ -z "$PY" ]; then
  for c in python3.12 python3.13 python3; do
    if command -v "$c" >/dev/null 2>&1 && ok "$c"; then PY="$(command -v "$c")"; break; fi
  done
fi
if [ -z "$PY" ]; then
  echo "Python 3.12 or later was not found. Install it from python.org (it includes Tk), then open this file again."
  exit 9
fi
exec "$PY" -B -I "$DIR/lancer.py" "$@"
