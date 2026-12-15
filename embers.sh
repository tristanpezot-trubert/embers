#!/usr/bin/env bash
# Run Embers from anywhere; extra arguments go to the game (e.g. ./embers.sh solo --hard)
cd "$(dirname "$(readlink -f "$0")")" && exec .venv/bin/python main.py "$@"
