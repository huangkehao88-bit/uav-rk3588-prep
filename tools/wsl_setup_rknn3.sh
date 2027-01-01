#!/bin/bash
# 用 CPU 版 torch 补齐 rknn-toolkit2 依赖
# CUDA 版 torch 3GB+ 走阿里云会卡，CPU 版 800MB 走 SJTU 实测 61MB/s
set -e
VENV=$HOME/venvs/rknn
MIRROR="https://mirrors.aliyun.com/pypi/simple/"
HOSTARGS="--trusted-host mirrors.aliyun.com"

echo "=== 0. 清掉上次下载的碎片缓存 ==="
du -sh ~/.cache/pip 2>/dev/null
rm -rf ~/.cache/pip/http-v2 ~/.cache/pip/http 2>/dev/null || true
echo "已清理"

echo ""
echo "=== 1. 装 CPU 版 torch（SJTU 镜像）==="
"$VENV/bin/pip" install "torch==2.4.0+cpu" \
  -f https://mirror.sjtu.edu.cn/pytorch-wheels/cpu/torch_stable.html 2>&1 | tail -8

echo ""
echo "=== 2. 装其余依赖（阿里云）==="
"$VENV/bin/pip" install \
  "fast-histogram>=0.11" \
  "onnxruntime>=1.17.0" \
  "opencv-python-headless>=4.5.5.64" \
  "scipy>=1.9.3" \
  "tqdm>=4.64.1" \
  -i "$MIRROR" $HOSTARGS 2>&1 | tail -8

echo ""
echo "=== 3. 验证 ==="
"$VENV/bin/python" -c "
import torch
print('torch', torch.__version__, '| CUDA:', torch.cuda.is_available())
from rknn.api import RKNN
print('RKNN API 可导入')
import numpy, onnx
print('numpy', numpy.__version__, '| onnx', onnx.__version__)
"

echo ""
echo "=== 4. 版本汇总 ==="
"$VENV/bin/pip" list 2>/dev/null | grep -iE "^(rknn|torch|onnx|numpy|protobuf|scipy|opencv|fast-histogram|tqdm)"
echo ""
echo "=== 5. 磁盘占用 ==="
du -sh "$VENV"
