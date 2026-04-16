#!/usr/bin/env bash
set -eu

ROOT="/home/a524405/doc2spec"
LOG_DIR="$ROOT/logs/model_servers"
LOG_FILE="$LOG_DIR/qwen3_8b.log"
PORT="${DOC2SPEC_QWEN3_8B_SERVER_PORT:-8213}"
SESSION_NAME="doc2spec-qwen3-8b"

mkdir -p "$LOG_DIR"

if tmux has-session -t "$SESSION_NAME" 2>/dev/null; then
  echo "qwen3-8b server already running: $SESSION_NAME"
  exit 0
fi

tmux new-session -d -s "$SESSION_NAME" \
  "cd \"$ROOT\" && source .venv/bin/activate && export PYTHONPATH=\"$ROOT/src\${PYTHONPATH:+:\$PYTHONPATH}\" && export CUDA_VISIBLE_DEVICES=\"${DOC2SPEC_QWEN3_8B_CUDA_VISIBLE_DEVICES:-1}\" && export DOC2SPEC_QWEN_SERVER_MODEL_PATH=\"${DOC2SPEC_QWEN3_8B_MODEL_PATH:-/home/a524405/models/qwen3-8b}\" && export DOC2SPEC_QWEN_SERVER_MODEL_LABEL=\"qwen3-8b\" && uvicorn doc2spec.model_servers.qwen_server:create_app --factory --host 127.0.0.1 --port \"$PORT\" >>\"$LOG_FILE\" 2>&1"

echo "qwen3-8b server started on 127.0.0.1:$PORT session=$SESSION_NAME"
