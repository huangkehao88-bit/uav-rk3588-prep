#!/bin/bash
export DEBIAN_FRONTEND=noninteractive
echo "=== 1. 装 colcon ==="
apt-get install -y -qq python3-colcon-common-extensions python3-rosdep2 2>&1 | tail -5
which colcon
echo ""
echo "=== 2. 装 onnxruntime（旧 pip 不用 --break-system-packages）==="
pip3 install onnxruntime 2>&1 | tail -4
python3 -c "import onnxruntime as ort; print('onnxruntime', ort.__version__); print('providers', ort.get_available_providers())"