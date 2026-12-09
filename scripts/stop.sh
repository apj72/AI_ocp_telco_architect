#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."
ROOT=$(pwd)
PIDFILE="work/architect.pid"

stopped=false

if [[ -f "$PIDFILE" ]]; then
  PID=$(cat "$PIDFILE")
  if kill -0 "$PID" 2>/dev/null; then
    COMMAND=$(ps -p "$PID" -o command=)
    if [[ "$COMMAND" != *"$ROOT/.venv/bin/python -m uvicorn tps.app:app"* ]]; then
      echo "Refusing to stop PID $PID: it does not belong to this project." >&2
      exit 1
    fi
    kill "$PID"
    echo "Stopped (PID $PID)"
    stopped=true
  else
    echo "Process $PID already gone"
  fi
  rm -f "$PIDFILE"
fi

if ! $stopped; then
  echo "Not running."
fi
