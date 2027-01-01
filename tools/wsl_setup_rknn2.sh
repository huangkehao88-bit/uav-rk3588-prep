#!/bin/bash
# 补全 rknn-toolkit2 的全部依赖（torch 是 rknn.api 的硬依赖）
set -e
VENV=$HOME/venvs/rknn
MIRROR="https://mirrors.aliyun.com/pypi/simple/"
HOSTARGS="--trusted-host mirrors.aliyun.com"

echo "=== 1. 先装 torch（最大的一坨）==="
"$VENV/bin/pip" install "torch==2.4.0" -i "$MIRROR" $HOSTARGS 2>&1 | tail -5

echo ""
echo "=== 2. 装其余依赖 ==="
"$VENV/bin/pip" install \
  "fast-histogram>=0.11" \
  "onnxruntime>=1.17.0" \
  "opencv-python>=4.5.5.64" \
  "scipy>=1.9.3" \
  "tqdm>=4.64.1" \
  -i "$MIRROR" $HOSTARGS 2>&1 | tail -5

echo ""
echo "=== 3. 验证 ==="
"$VENV/bin/python" -c "
from rknn.api import RKNN
print('RKNN API 可导入')
import torch
print('torch', torch.__version__)
import numpy
print('numpy', numpy.__version__)
"

echo ""
echo "=== 4. 版本汇总 ==="
"$VENV/bin/pip" list 2>/dev/null | grep -iE "^(rknn|torch|onnx|numpy|protobuf|scipy|opencv|fast-histogram|tqdm)"
