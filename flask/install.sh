#!/bin/sh
set -eu
cd "$(dirname "$0")"
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pip check
.venv/bin/python -c 'import flask, pymodbus, serial, numpy'
echo "Instalado. Configure settings.py y ejecute ./run.sh"
