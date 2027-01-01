#!/bin/bash
echo "=== apt 错误详情 ==="
tail -15 /tmp/usbip_dep.log 2>/dev/null
echo ""
echo "=== 找 usbip 可执行 ==="
find /usr -name "usbip" -type f 2>/dev/null | head -5
echo ""
echo "=== 试单独装 usbip ==="
apt-get install -y usbip 2>&1 | tail -8
echo ""
echo "=== 再找 ==="
which usbip 2>/dev/null || find / -name "usbip" -type f 2>/dev/null | grep -v proc | head -3