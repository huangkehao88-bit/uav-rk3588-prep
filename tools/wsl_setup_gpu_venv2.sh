#!/bin/bash
# 在 gpu venv 里装真正支持 sm_120 的 torch 2.7.0+cu128（阿里云镜像）
set -e
VENV=$HOME/venvs/gpu
ALI="https://mirrors.aliyun.com/pytorch-wheels/cu128/"
MIRROR="https://mirrors.aliyun.com/pypi/simple/"
HOSTARGS="--trusted-host mirrors.aliyun.com"

echo "=== 0. GPU ==="
nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader

echo ""
echo "=== 1. 卸掉之前装的 cu126 版 ==="
"$VENV/bin/pip" uninstall -y torch triton 2>&1 | tail -3 || true

echo ""
echo "=== 2. 装 torch 2.7.0+cu128（阿里云 cu128 目录）==="
"$VENV/bin/pip" install "torch==2.7.0+cu128" -f "$ALI" 2>&1 | tail -12

echo ""
echo "=== 3. 补 numpy ==="
"$VENV/bin/pip" install "numpy==1.26.4" -i "$MIRROR" $HOSTARGS -q

echo ""
echo "=== 4. 实测 GPU ==="
"$VENV/bin/python" -c "
import time, torch
print('torch          :', torch.__version__)
print('cuda built     :', torch.version.cuda)
print('cuda available :', torch.cuda.is_available())
if torch.cuda.is_available():
    print('device         :', torch.cuda.get_device_name(0))
    print('capability     :', torch.cuda.get_device_capability(0))
    a = torch.randn(2000, 2000, device='cuda')
    b = torch.randn(2000, 2000, device='cuda')
    for _ in range(3):
        a @ b
    torch.cuda.synchronize()
    t = time.time()
    for _ in range(10):
        a @ b
    torch.cuda.synchronize()
    print('矩阵乘         : 成功, %.2f ms/次' % ((time.time()-t)*100))
    print('显存已用       : %.0f MiB' % (torch.cuda.memory_allocated()/1024/1024))
" 2>&1

echo ""
echo "=== 5. 汇总 ==="
"$VENV/bin/pip" list 2>/dev/null | grep -iE "^(torch|triton|numpy)"
du -sh "$VENV"
