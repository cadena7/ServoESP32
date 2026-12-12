#!/bin/sh
set -eu
cd "$(dirname "$0")"
[ -x .venv/bin/python ] || { echo "Falta el entorno. No se verificó el paro de los ejes." >&2; exit 1; }
exec .venv/bin/python service.py stop
