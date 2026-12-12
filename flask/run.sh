#!/bin/sh
set -eu
cd "$(dirname "$0")"
[ -x .venv/bin/python ] || { echo "Ejecute ./install.sh primero." >&2; exit 1; }
exec .venv/bin/python service.py start
