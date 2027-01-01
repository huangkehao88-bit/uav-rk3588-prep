#!/bin/bash
# 检查 WSL 里的 Python 环境，确认能否替代 VM 的 rknn venv
echo "--- 系统 python3 关键包 ---"
python3 -c "
import onnxruntime, numpy, cv2
print('onnxruntime', onnxruntime.__version__)
print('numpy      ', numpy.__version__)
print('cv2        ', cv2.__version__)
" 2>&1

echo ""
echo "--- rknn-toolkit2 ---"
python3 -c "
try:
    import rknn
    print('rknn-toolkit2 已装')
except ImportError as e:
    print('未装:', e)
" 2>&1

echo ""
echo "--- pip list 里找 rknn/onnx/opencv ---"
pip3 list 2>/dev/null | grep -iE 'rknn|onnx|numpy|opencv'

echo ""
echo "--- 有没有 venv ---"
ls -d /home/hkh/venvs/* 2>/dev/null || echo "(无 venv 目录)"
