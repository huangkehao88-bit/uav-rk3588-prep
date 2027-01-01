#!/bin/bash
export DEBIAN_FRONTEND=noninteractive
echo "=== 装 linux-tools-generic + hwdata ==="
apt-get install -y -qq linux-tools-generic hwdata 2>&1 | tail -6
echo "rc=$?"
echo ""
echo "=== 找 usbip ==="
ls /usr/lib/linux-tools/*/usbip 2>/dev/null
find /usr/lib/linux-tools -name "usbip" 2>/dev/null
echo ""
echo "=== 建软链 ==="
UB=$(ls /usr/lib/linux-tools/*/usbip 2>/dev/null | head -1)
if [ -n "$UB" ]; then
  ln -sf "$UB" /usr/local/bin/usbip
  echo "链接: /usr/local/bin/usbip -> $UB"
  usbip version 2>&1 | head -2
else
  echo "  仍未找到 usbip"
fi