#!/bin/bash
echo "=== 清理慢 clone ==="
pkill -9 -f "git clone" 2>/dev/null
pkill -9 -f "git-remote-https" 2>/dev/null
sleep 2
rm -rf /opt/ardupilot-src/ardupilot
echo ""
echo "=== 用 gh-proxy 镜像 clone ==="
mkdir -p /opt/ardupilot-src
cd /opt/ardupilot-src
time git clone --depth 1 https://gh-proxy.com/https://github.com/ArduPilot/ardupilot.git ardupilot 2>&1 | tail -8
echo ""
echo "=== 结果 ==="
du -sh ardupilot 2>/dev/null
cd ardupilot 2>/dev/null && git rev-parse --short HEAD && git log -1 --format="%ci %s" | head -1