#!/bin/bash
# 在 WSL2 建 GPU 专用 venv：torch cu128 支持 Blackwell sm_120
# 和 rknn venv 分开，因为 rknn 要求 torch<=2.4.0（不支持 sm_120）
set -e
VENV=$HOME/venvs/gpu
SJTU="https://mirror.sjtu.edu.cn/pytorch-wheels/cu128/torch_stable.html"
MIRROR="https://mirrors.aliyun.com/pypi/simple/"
HOSTARGS="--trusted-host mirrors.aliyun.com"

echo "=== 0. GPU ==="
nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader

echo ""
echo "=== 1. cu128 目录可达性 ==="
curl -sI --max-time 20 "$SJTU" 2>&1 | head -3

echo ""
echo "=== 2. 建 gpu venv ==="
python3 -m venv "$VENV"
"$VENV/bin/pip" install --upgrade pip -i "$MIRROR" $HOSTARGS -q
echo "venv: $VENV"

echo ""
echo "=== 3. 装 torch 2.7.0（cu128，首个支持 sm_120 的稳定版）==="
"$VENV/bin/pip" install "torch==2.7.0" -f "$SJTU" 2>&1 | tail -8

echo ""
echo "=== 4. 实测 GPU ==="
"$VENV/bin/python" -c "
import time
import torch
print('torch          :', torch.__version__)
print('cuda built     :', torch.version.cuda)
print('cuda available :', torch.cuda.is_available())
if torch.cuda.is_available():
    print('device         :', torch.cuda.get_device_name(0))
    print('capability     :', torch.cuda.get_device_capability(0))
    a = torch.randn(2000, 2000, device='cuda')
    b = torch.randn(2000, 2000, device='cuda')
    for _ in range(3):
        c = a @ b
    torch.cuda.synchronize()
    t = time.time()
    for _ in range(10):
        c = a @ b
    torch.cuda.synchronize()
    print('矩阵乘         : 成功, %.2f ms/次' % ((time.time() - t) * 100))
    print('显存已用       : %.0f MiB' % (torch.cuda.memory_allocated() / 1024 / 1024))
"

echo ""
echo "=== 5. 汇总 ==="
"$VENV/bin/pip" list 2>/dev/null | grep -iE "^(torch|triton|numpy)"
du -sh "$VENV"
