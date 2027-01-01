#!/bin/bash
echo "=== 降 numpy 到 1.26 ==="
pip3 install "numpy==1.26.4" 2>&1 | tail -3
echo ""
echo "=== 复测三件套 ==="
python3 -c "import numpy; print('numpy ', numpy.__version__)" 2>&1 | tail -2
python3 -c "import cv2; print('cv2   ', cv2.__version__)" 2>&1 | tail -2
python3 -c "import onnxruntime as ort; print('ort   ', ort.__version__, ort.get_available_providers())" 2>&1 | grep -v "GPU device" | tail -2