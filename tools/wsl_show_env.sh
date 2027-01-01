#!/bin/bash
# 在终端里直观展示 WSL2 的两个 Python 环境能力
clear
echo "================================================================"
echo "  WSL2 Python 环境分工验证"
echo "================================================================"
echo ""
echo "### 硬件 ###"
nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv
echo ""
echo "================================================================"
echo "  环境 1: ~/venvs/gpu   →  GPU 推理 / 训练"
echo "================================================================"
~/venvs/gpu/bin/python - <<'PY'
import time, torch
print(f"  torch           : {torch.__version__}")
print(f"  CUDA 编译版本   : {torch.version.cuda}")
print(f"  cuda.is_available: {torch.cuda.is_available()}")
print(f"  设备            : {torch.cuda.get_device_name(0)}")
print(f"  算力            : sm_{''.join(map(str, torch.cuda.get_device_capability(0)))}")
a = torch.randn(4000, 4000, device='cuda')
b = torch.randn(4000, 4000, device='cuda')
for _ in range(5): a @ b
torch.cuda.synchronize()
t = time.time()
for _ in range(20): a @ b
torch.cuda.synchronize()
ms = (time.time() - t) * 1000 / 20
print(f"  4000x4000 矩阵乘: {ms:.2f} ms/次  ({1000/ms:.0f} 次/秒)")
print(f"  显存占用        : {torch.cuda.memory_allocated()/1024/1024:.0f} MiB")
print()
print("  ==> 结论：GPU 可用，可以做推理和训练")
PY

echo ""
echo "================================================================"
echo "  环境 2: ~/venvs/rknn  →  INT8 量化（不依赖 GPU）"
echo "================================================================"
~/venvs/rknn/bin/python - <<'PY'
import torch
print(f"  torch           : {torch.__version__}")
print(f"  cuda.is_available: {torch.cuda.is_available()}")
print(f"  (torch 2.4.0 不含 sm_120 内核，这里用不到 GPU)")
from rknn.api import RKNN
print(f"  RKNN API        : 可导入 ✓")
import numpy, onnx
print(f"  numpy           : {numpy.__version__}")
print(f"  onnx            : {onnx.__version__}")
print()
print("  ==> 结论：RKNN 量化工具链就绪")
PY

echo ""
echo "================================================================"
echo "  结论"
echo "================================================================"
echo "  GPU 走 ~/venvs/gpu    (torch 2.7.0+cu128, sm_120 有内核)"
echo "  量化走 ~/venvs/rknn   (torch 2.4.0, rknn-toolkit2 2.5.0)"
echo "  两者互不干扰，都可用"
echo ""
