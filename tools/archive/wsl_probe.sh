#!/bin/bash
# 探测各 ROS2 镜像在 WSL2 里是否可达
# 用法：wsl -d Ubuntu-22.04 bash /mnt/d/Projects/uav-rk3588-prep/tools/wsl_probe.sh
set +e
for h in mirrors.aliyun.com mirrors.ustc.edu.cn repo.huaweicloud.com mirrors.tuna.tsinghua.edu.cn; do
  echo "=== $h ==="
  timeout 8 curl -4 -sI "https://$h/ros2/ubuntu/dists/jammy/InRelease" 2>&1 | head -2
  echo "--- 退出码 $? ---"
done
echo "===== 基础网络是否通（阿里云 pypi）====="
timeout 8 curl -4 -sI https://mirrors.aliyun.com/pypi/simple/ 2>&1 | head -1
echo "===== DNS 解析 ====="
getent hosts mirrors.aliyun.com | head -2
getent hosts mirrors.ustc.edu.cn | head -2
