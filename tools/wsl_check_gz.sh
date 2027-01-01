#!/bin/bash
set +e
echo "===== 已装的 gz/ignition 相关包 ====="
dpkg -l 2>/dev/null | grep -iE "gz-sim|gz-tools|gz-transport|ignition|ros-humble-ros-gz" | awk '{print $2, $3}'
echo ""
echo "===== /usr/bin 下的 gz 命令 ====="
ls /usr/bin/ 2>/dev/null | grep -iE "^gz|^ign" || echo "无"
echo ""
echo "===== 候选包 ====="
apt-cache policy ros-humble-ros-gz-sim gz-sim6 gz-tools2 2>/dev/null | grep -E "^[a-z]|Candidate" | head -12
