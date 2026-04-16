#!/usr/bin/env bash
set -eu

ROOT="/home/a524405/doc2spec"
LOG_DIR="$ROOT/logs/model_servers"
LOG_FILE="$LOG_DIR/glm_ocr.log"
PORT="${DOC2SPEC_GLM_OCR_SERVER_PORT:-8212}"
SESSION_NAME="doc2spec-glm-ocr"

mkdir -p "$LOG_DIR"

if tmux has-session -t "$SESSION_NAME" 2>/dev/null; then
  echo "glm-ocr server already running: $SESSION_NAME"
  exit 0
fi

tmux new-session -d -s "$SESSION_NAME" \
  "cd \"$ROOT\" && source .venv/bin/activate && export PYTHONPATH=\"$ROOT/src\${PYTHONPATH:+:\$PYTHONPATH}\" && export CUDA_VISIBLE_DEVICES=\"${DOC2SPEC_GLM_OCR_CUDA_VISIBLE_DEVICES:-0}\" && uvicorn doc2spec.model_servers.glm_ocr_server:create_app --factory --host 127.0.0.1 --port \"$PORT\" >>\"$LOG_FILE\" 2>&1"

echo "glm-ocr server started on 127.0.0.1:$PORT session=$SESSION_NAME"
