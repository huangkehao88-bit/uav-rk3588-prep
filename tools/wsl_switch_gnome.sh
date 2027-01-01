#!/bin/bash
echo "=== 补起 xrdp-sesman ==="
pgrep -a xrdp-sesman | head -2
if ! pgrep xrdp-sesman > /dev/null; then
  /usr/sbin/xrdp-sesman
  sleep 2
fi
pgrep -a xrdp-sesman | head -2
echo ""
echo "=== 把 boot 脚本补上 sesman ==="
if ! grep -q "xrdp-sesman" /usr/local/bin/wsl-boot.sh; then
  sed -i 's|^/usr/sbin/xrdp >> \$LOG 2>&1|/usr/sbin/xrdp-sesman >> $LOG 2>\&1\nsleep 1\n/usr/sbin/xrdp >> $LOG 2>\&1|' /usr/local/bin/wsl-boot.sh
  echo "已补"
fi
grep -A3 "xrdp" /usr/local/bin/wsl-boot.sh | head -6
echo ""
echo "=== 切换 .xsession 到 GNOME ==="
cp /mnt/d/Projects/uav-rk3588-prep/tools/xsession_gnome /home/hkh/.xsession
sed -i 's/\r$//' /home/hkh/.xsession
chown hkh:hkh /home/hkh/.xsession
chmod 755 /home/hkh/.xsession
cat /home/hkh/.xsession