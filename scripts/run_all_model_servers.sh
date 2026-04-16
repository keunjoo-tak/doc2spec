#!/usr/bin/env bash
set -eu

ROOT="/home/a524405/doc2spec"
QWEN3_32B_BACKEND="${DOC2SPEC_QWEN3_32B_BACKEND:-transformers}"

"$ROOT/scripts/run_docling_server.sh"
"$ROOT/scripts/run_glm_ocr_server.sh"
"$ROOT/scripts/run_qwen3_8b_server.sh"

case "$QWEN3_32B_BACKEND" in
  transformers)
    "$ROOT/scripts/run_qwen3_32b_server.sh"
    ;;
  vllm)
    "$ROOT/scripts/run_qwen3_32b_vllm_server.sh"
    ;;
  *)
    echo "unsupported DOC2SPEC_QWEN3_32B_BACKEND: $QWEN3_32B_BACKEND" >&2
    exit 1
    ;;
esac
