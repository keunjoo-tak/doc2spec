#!/usr/bin/env bash
set -eu

ROOT="/home/a524405/doc2spec"
LOG_DIR="$ROOT/logs/model_servers"
LOG_FILE="$LOG_DIR/docling.log"
PORT="${DOC2SPEC_DOCLING_SERVER_PORT:-8211}"
SESSION_NAME="doc2spec-docling"

mkdir -p "$LOG_DIR"

if tmux has-session -t "$SESSION_NAME" 2>/dev/null; then
  echo "docling server already running: $SESSION_NAME"
  exit 0
fi

tmux new-session -d -s "$SESSION_NAME" \
  "cd \"$ROOT\" && source .venv/bin/activate && export PYTHONPATH=\"$ROOT/src\${PYTHONPATH:+:\$PYTHONPATH}\" && uvicorn doc2spec.model_servers.docling_server:create_app --factory --host 127.0.0.1 --port \"$PORT\" >>\"$LOG_FILE\" 2>&1"

echo "docling server started on 127.0.0.1:$PORT session=$SESSION_NAME"
