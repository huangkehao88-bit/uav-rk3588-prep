#!/bin/bash
# 查 WSLg 的 OpenGL 实现，并对比软件渲染（llvmpipe）
set +e
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq mesa-utils 2>&1 | tail -1
echo "===== 默认（WSLg 的 D3D12 转译）====="
glxinfo -B 2>&1 | grep -iE "OpenGL renderer|OpenGL version|OpenGL core|Device|Accelerated" | head -8
echo ""
echo "===== 强制软件渲染 llvmpipe ====="
LIBGL_ALWAYS_SOFTWARE=1 GALLIUM_DRIVER=llvmpipe glxinfo -B 2>&1 | grep -iE "OpenGL renderer|OpenGL version|OpenGL core|Device|Accelerated" | head -8
echo ""
echo "===== 可用的 GL 驱动 ====="
ls /usr/lib/x86_64-linux-gnu/dri/ 2>/dev/null | head -12
