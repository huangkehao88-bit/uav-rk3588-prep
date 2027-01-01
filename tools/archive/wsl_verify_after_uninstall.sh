#!/bin/bash
# 卸载 VMware 后，验证 WSL2 各环境未受影响
echo "================================================"
echo "  WSL2 环境完整性检查（VMware 卸载后）"
echo "================================================"
echo ""

echo "### 1. 发行版 ###"
cat /etc/os-release | grep -E "^PRETTY_NAME"
uname -r

echo ""
echo "### 2. ROS2 ###"
source /opt/ros/humble/setup.bash 2>/dev/null
echo "ROS_DISTRO = $ROS_DISTRO"
echo "包数量     = $(ros2 pkg list 2>/dev/null | wc -l)"

echo ""
echo "### 3. Gazebo ###"
ign gazebo --versions 2>/dev/null | head -2 || echo "未找到 ign gazebo"

echo ""
echo "### 4. GPU 直通 ###"
nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader 2>&1
echo -n "torch: "
~/venvs/gpu/bin/python -c "import torch; print(torch.__version__, '| cuda available:', torch.cuda.is_available())" 2>&1 | tail -1

echo ""
echo "### 5. RKNN 量化环境 ###"
~/venvs/rknn/bin/python -c "
from rknn.api import RKNN
print('RKNN API 可用')
import rknn
print('rknn-toolkit2 已加载')
" 2>&1 | tail -2

echo ""
echo "### 6. ROS2 工作空间 ###"
ls /mnt/d/Projects/uav-rk3588-prep/ros2_ws/install/ 2>/dev/null | grep "uav_" || echo "未构建"

echo ""
echo "### 7. 关键文件 ###"
REPO=/mnt/d/Projects/uav-rk3588-prep
echo "模型文件: $(find $REPO/models -name '*.onnx' -o -name '*.rknn' 2>/dev/null | wc -l) 个"
echo "实验数据: $(ls $REPO/docs/results/*.json 2>/dev/null | wc -l) 个 json"
echo "环境快照: $(ls $REPO/docs/vm-snapshot/*.txt 2>/dev/null | wc -l) 个 txt"

echo ""
echo "================================================"
echo "  全部通过 = WSL2 完全接替 VMware"
echo "================================================"
