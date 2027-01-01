#!/bin/bash
# 在 WSL2 里重建 VM 时期用于 INT8 量化的 rknn-toolkit2 环境
# 这样删掉 VMware 之后，量化能力仍然保留
# 用法：bash wsl_setup_rknn.sh
set -e

WHEEL=$(ls /mnt/d/Projects/uav-rk3588-prep/models/wheels/rknn_toolkit2-*.whl 2>/dev/null | head -1)
if [ -z "$WHEEL" ]; then
  echo "找不到 wheel，请确认 models/wheels/ 下有 rknn_toolkit2-*.whl"
  exit 1
fi

VENV=$HOME/venvs/rknn
MIRROR="https://mirrors.aliyun.com/pypi/simple/"
HOSTARGS="--trusted-host mirrors.aliyun.com"

echo "=== 0. 信息 ==="
echo "wheel: $WHEEL"
python3 --version

echo ""
echo "=== 1. 建 venv ==="
mkdir -p "$HOME/venvs"
python3 -m venv "$VENV"
echo "venv: $VENV"

echo ""
echo "=== 2. 升级 pip ==="
"$VENV/bin/pip" install --upgrade pip -i "$MIRROR" $HOSTARGS -q

echo ""
echo "=== 3. 装 rknn-toolkit2 本体（不拉依赖）==="
"$VENV/bin/pip" install "$WHEEL" --no-deps -q
echo "本体装好"

echo ""
echo "=== 4. 补关键依赖（跳过 torch/matplotlib/opencv：体积大，先验证 import）==="
"$VENV/bin/pip" install \
  numpy==1.26.4 \
  onnx==1.16.1 \
  protobuf==4.25.4 \
  ruamel.yaml \
  psutil \
  -i "$MIRROR" $HOSTARGS -q
echo "依赖装好"

echo ""
echo "=== 5. 验证 ==="
"$VENV/bin/python" -c "
import rknn
print('rknn-toolkit2 版本路径:', rknn.__file__)
from rknn.api import RKNN
print('RKNN API 可导入')
import numpy, onnx
print('numpy', numpy.__version__, '| onnx', onnx.__version__)
"

echo ""
echo "=== 6. 装好的包 ==="
"$VENV/bin/pip" list 2>/dev/null | grep -iE "rknn|onnx|numpy|protobuf|ruamel"
