#!/usr/bin/env bash
cd "$(dirname "$0")" || exit 1
PORT="${PORT:-8000}" python3 app.py --open
