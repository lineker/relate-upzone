#!/usr/bin/env bash
# Wrapper so `./upzone <cmd>` uses the repo venv automatically.
REPO="$(cd "$(dirname "$0")" && pwd)"
exec "$REPO/.venv/bin/python" -m upzone "$@"
