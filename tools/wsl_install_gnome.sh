#!/bin/bash
export DEBIAN_FRONTEND=noninteractive
echo "=== 开始安装 Ubuntu 原生桌面 GNOME（ubuntu-desktop-minimal）==="
apt-get update -qq
apt-get install -y -qq ubuntu-desktop-minimal 2>&1 | tail -15
echo ""
echo "=== 检查 gnome-session ==="
which gnome-session gnome-shell 2>&1
dpkg -l | grep -E "gnome-shell|ubuntu-session" | head -5
echo "=== 完成 ==="
