#!/usr/bin/env bash
set -eu

ROOT="/home/a524405/doc2spec"

for session_name in doc2spec-docling doc2spec-glm-ocr doc2spec-qwen3-8b doc2spec-qwen3-32b doc2spec-qwen3-32b-vllm; do
  if tmux has-session -t "$session_name" 2>/dev/null; then
    tmux kill-session -t "$session_name"
    echo "stopped $session_name"
  fi
done
