#!/bin/sh
set -eu
cd "$(dirname "$0")"
if [ -f .server.pid ] && python3 -c "from service import running; raise SystemExit(running() is None)"; then
    ./stop.sh
fi
if [ -d .venv ]; then
    [ -f .venv/pyvenv.cfg ] || { echo ".venv no parece un entorno virtual." >&2; exit 1; }
    rm -rf -- .venv
fi
echo "Entorno desinstalado."
