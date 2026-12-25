#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MODEL_DIR="$ROOT_DIR/models"
mkdir -p "$MODEL_DIR"

QUANT="${1:-q5_k_m-imat}"
LM_FILE="VisionPsy2-850M-${QUANT}.gguf"
MMPROJ_FILE="mmproj-VisionPsy2-850M-q8.gguf"

if [ ! -f "$MODEL_DIR/$MMPROJ_FILE" ]; then
  echo "Downloading $MMPROJ_FILE..."
  curl -fL "https://huggingface.co/qvac/VisionPsy2-850M-GGUF/resolve/main/${MMPROJ_FILE}" \
    -o "$MODEL_DIR/$MMPROJ_FILE"
fi

if [ ! -f "$MODEL_DIR/$LM_FILE" ]; then
  echo "Downloading $LM_FILE..."
  curl -fL "https://huggingface.co/qvac/VisionPsy2-850M-GGUF/resolve/main/${LM_FILE}" \
    -o "$MODEL_DIR/$LM_FILE"
fi

echo "Models ready in $MODEL_DIR:"
ls -lh "$MODEL_DIR"
