#!/bin/bash
# rknn-toolkit2 环境重建（第二版）
# 修正点：
#   1. SJTU 的 cu124 目录版本号不带 +cu124 后缀，用纯版本号 torch==2.4.0
#   2. numpy 必须锁 1.26.4（rknn 要求 <=1.26.4，否则被拉到 2.2.6）
#   3. rknn 要 opencv-python 不是 headless
set -e
VENV=$HOME/venvs/rknn
SJTU="https://mirror.sjtu.edu.cn/pytorch-wheels/cu124/torch_stable.html"
MIRROR="https://mirrors.aliyun.com/pypi/simple/"
HOSTARGS="--trusted-host mirrors.aliyun.com"

echo "=== 0. GPU ==="
nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader

echo ""
echo "=== 1. 清碎片 ==="
rm -rf ~/.cache/pip/http-v2 2>/dev/null || true

echo ""
echo "=== 2. 装 torch 2.4.0（SJTU cu124 目录，版本号不带后缀）==="
"$VENV/bin/pip" install "torch==2.4.0" -f "$SJTU" 2>&1 | tail -10

echo ""
echo "=== 3. 锁 numpy 1.26.4 + 补其余依赖 ==="
"$VENV/bin/pip" install \
  "numpy==1.26.4" \
  "onnx==1.16.1" \
  "protobuf==4.25.4" \
  "ruamel.yaml" \
  "psutil" \
  "fast-histogram>=0.11" \
  "onnxruntime>=1.17.0" \
  "opencv-python==4.10.0.84" \
  "scipy>=1.9.3" \
  "tqdm>=4.64.1" \
  -i "$MIRROR" $HOSTARGS 2>&1 | tail -10

echo ""
echo "=== 4. torch 与 GPU 实测 ==="
"$VENV/bin/python" -c "
import torch
print('torch          :', torch.__version__)
print('cuda built     :', torch.version.cuda)
print('cuda available :', torch.cuda.is_available())
if torch.cuda.is_available():
    print('device         :', torch.cuda.get_device_name(0))
    print('capability     :', torch.cuda.get_device_capability(0))
    try:
        a = torch.randn(1000, 1000, device='cuda')
        b = torch.randn(1000, 1000, device='cuda')
        c = a @ b
        torch.cuda.synchronize()
        print('矩阵乘         : 成功（sm_120 有内核）')
    except Exception as e:
        print('矩阵乘         : 失败 ->', type(e).__name__, str(e)[:150])
"

echo ""
echo "=== 5. rknn 验证 ==="
"$VENV/bin/python" -c "
import numpy, torch
print('numpy', numpy.__version__)
from rknn.api import RKNN
print('RKNN API 可导入 ✓')
" 2>&1

echo ""
echo "=== 6. 汇总 ==="
"$VENV/bin/pip" list 2>/dev/null | grep -iE "^(rknn|torch|onnx|numpy|protobuf|scipy|opencv|fast-histogram|tqdm)"
du -sh "$VENV"
