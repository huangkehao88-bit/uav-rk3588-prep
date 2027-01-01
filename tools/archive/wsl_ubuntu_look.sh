#!/bin/bash
set -e
export DEBIAN_FRONTEND=noninteractive
echo "=== 1. 安装 Ubuntu 壁纸 + Yaru 主题 + dock ==="
apt-get update -qq
apt-get install -y -qq ubuntu-wallpapers-jammy yaru-theme-gtk yaru-theme-icon plank 2>&1 | tail -8
echo ""
echo "=== 2. 壁纸文件 ==="
ls /usr/share/backgrounds/ | grep -i -E "warty|jammy|ubuntu" | head -10
echo ""
echo "=== 3. Yaru 主题 ==="
ls /usr/share/themes/ | grep -i yaru | head
echo ""
echo "=== 4. Yaru 图标 ==="
ls /usr/share/icons/ | grep -i yaru | head
echo "=== 完成 ==="
