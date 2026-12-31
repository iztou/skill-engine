#!/bin/sh
set -eu
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ] || [ ! -f .models/mini/model_quantized.onnx ]; then
  echo "请先在项目目录运行 ./setup.sh"
  exit 1
fi
exec ./engine console --open
