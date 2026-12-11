#!/bin/sh
cd "$(dirname "$0")" || exit 1
PY=python3
[ -x VideoLingo/.venv/bin/python ] && PY=VideoLingo/.venv/bin/python
exec "$PY" videolingo.py --stop
