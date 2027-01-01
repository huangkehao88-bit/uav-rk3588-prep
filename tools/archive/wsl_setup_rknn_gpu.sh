#!/bin/bash
# rknn-toolkit2 的 torch 依赖：必须 <=2.4.0（rknn 硬约束），用 cu124 版
# 装完实测 sm_120 能否真跑，用结果判定这个 venv 能不能用 GPU
set -e
VENV=$HOME/venvs/rknn
SJTU="https://mirror.sjtu.edu.cn/pytorch-wheels/cu124/torch_stable.html"
MIRROR="https://mirrors.aliyun.com/pypi/simple/"
HOSTARGS="--trusted-host mirrors.aliyun.com"

echo "=== 0. 环境 ==="
nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader

echo ""
echo "=== 1. 清掉上次中断留下的碎片缓存 ==="
du -sh ~/.cache/pip 2>/dev/null || true
rm -rf ~/.cache/pip/http-v2 2>/dev/null || true

echo ""
echo "=== 2. 装 torch 2.4.0+cu124（rknn 要求 <=2.4.0）==="
"$VENV/bin/pip" install "torch==2.4.0+cu124" -f "$SJTU" 2>&1 | tail -12

echo ""
echo "=== 3. 其余依赖 ==="
"$VENV/bin/pip" install \
  "fast-histogram>=0.11" \
  "onnxruntime>=1.17.0" \
  "opencv-python-headless>=4.5.5.64" \
  "scipy>=1.9.3" \
  "tqdm>=4.64.1" \
  -i "$MIRROR" $HOSTARGS 2>&1 | tail -8

echo ""
echo "=== 4. 验证 torch ==="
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
        print('矩阵乘         : 失败 ->', type(e).__name__, str(e)[:200])
else:
    print('GPU 不可用，该 venv 只能做 CPU 量化')
" 2>&1

echo ""
echo "=== 5. 验证 rknn ==="
"$VENV/bin/python" -c "
from rknn.api import RKNN
print('RKNN API 可导入')
" 2>&1

echo ""
echo "=== 6. 汇总 ==="
"$VENV/bin/pip" list 2>/dev/null | grep -iE "^(rknn|torch|onnx|numpy|protobuf|scipy|opencv|fast-histogram|tqdm)"
du -sh "$VENV"
