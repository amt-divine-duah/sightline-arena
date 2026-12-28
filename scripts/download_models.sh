#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MODEL_DIR="$ROOT_DIR/models"
VOICE_DIR="$MODEL_DIR/voice"
mkdir -p "$MODEL_DIR"

QUANT="q5_k_m-imat"
WITH_VOICE=0
WITH_LORA=0
for arg in "$@"; do
  if [ "$arg" = "--with-voice" ]; then
    WITH_VOICE=1
  elif [ "$arg" = "--with-lora" ]; then
    WITH_LORA=1
  else
    QUANT="$arg"
  fi
done

LM_FILE="VisionPsy2-850M-${QUANT}.gguf"
MMPROJ_FILE="mmproj-VisionPsy2-850M-q8.gguf"
LORA_MERGED_FILE="VisionPsy2-850M-sightline-q8_0.gguf"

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

if [ "$WITH_LORA" -eq 1 ] && [ ! -f "$MODEL_DIR/$LORA_MERGED_FILE" ]; then
  echo "Downloading fine-tuned $LORA_MERGED_FILE from Hugging Face..."
  curl -fL "https://huggingface.co/Santana123/VisionPsy2-850M-SightLine-GGUF/resolve/main/${LORA_MERGED_FILE}" \
    -o "$MODEL_DIR/$LORA_MERGED_FILE"
fi

if [ "$WITH_VOICE" -eq 1 ]; then
  mkdir -p "$VOICE_DIR"
  if [ ! -f "$VOICE_DIR/en_US-lessac-medium.onnx" ]; then
    echo "Downloading Piper en_US-lessac-medium.onnx..."
    curl -fL "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/medium/en_US-lessac-medium.onnx?download=true" \
      -o "$VOICE_DIR/en_US-lessac-medium.onnx"
  fi
  if [ ! -f "$VOICE_DIR/en_US-lessac-medium.onnx.json" ]; then
    curl -fL "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/medium/en_US-lessac-medium.onnx.json?download=true" \
      -o "$VOICE_DIR/en_US-lessac-medium.onnx.json"
  fi
fi

echo "Models ready in $MODEL_DIR:"
ls -lh "$MODEL_DIR"
