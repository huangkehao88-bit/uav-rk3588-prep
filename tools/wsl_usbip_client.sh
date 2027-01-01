#!/bin/bash
export DEBIAN_FRONTEND=noninteractive
echo "=== 装 usbip 客户端 ==="
apt-get install -y -qq linux-tools-generic hwdata usbip > /tmp/usbip_dep.log 2>&1
echo "rc=$?"
echo ""
echo "=== usbip 在哪 ==="
which usbip || ls /usr/lib/linux-tools/*/usbip 2>/dev/null | head -1
echo ""
echo "=== 内核模块 ==="
modprobe usbip-core 2>&1
modprobe vhci-hcd 2>&1
lsmod | grep -E "usbip|vhci" || echo "  模块未加载"
echo ""
echo "=== lsusb 现状 ==="
lsusb 2>/dev/null