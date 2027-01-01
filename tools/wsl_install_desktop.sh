#!/bin/bash
# 给 WSL2 装完整 Linux 桌面（xfce4）+ xrdp，Windows 用 mstsc 连
set -e
export DEBIAN_FRONTEND=noninteractive
echo "=========== 开始 $(date '+%H:%M:%S') ==========="
sudo -E apt-get install -y xfce4 xfce4-goodies xrdp
echo "=========== 包装完 $(date '+%H:%M:%S') ==========="
# xfce 会话
echo "xfce4-session" > /home/hkh/.xsession
chown hkh:hkh /home/hkh/.xsession
chmod 644 /home/hkh/.xsession
# xrdp 需要读证书
sudo adduser xrdp ssl-cert 2>/dev/null || true
# 端口改 3390，避免和 Windows 自己的 3389 撞
sudo sed -i 's/^port=3389/port=3390/' /etc/xrdp/xrdp.ini
# 中文输入与显示设置
sudo sed -i 's/^#*max_bpp=.*/max_bpp=32/' /etc/xrdp/xrdp.ini || true
sudo systemctl enable xrdp
sudo systemctl restart xrdp
sleep 3
echo "=========== xrdp 状态 ==========="
systemctl is-active xrdp
systemctl is-active xrdp-sesman
echo "--- 端口 ---"
ss -tln 2>/dev/null | grep -E "3390" || echo "3390 未监听"
echo "=========== 完成 $(date '+%H:%M:%S') ==========="
