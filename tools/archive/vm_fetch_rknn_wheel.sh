#!/bin/bash
# 在 VM 里把 rknn-toolkit2 的 wheel 捞出来，供 WSL2 复用
set -x
echo "=== Python 版本 ==="
python3 --version

echo ""
echo "=== pip 缓存里找 rknn wheel ==="
find ~/.cache/pip -iname "*rknn*" 2>/dev/null | head -10

echo ""
echo "=== 从已装环境反查 wheel 来源 ==="
ls ~/venvs/rknn/lib/python3*/site-packages/ | grep -i rknn

echo ""
echo "=== dist-info 里的记录 ==="
cat ~/venvs/rknn/lib/python3*/site-packages/rknn_toolkit2-*.dist-info/direct_url.json 2>/dev/null
cat ~/venvs/rknn/lib/python3*/site-packages/rknn_toolkit2-*.dist-info/WHEEL 2>/dev/null

echo ""
echo "=== 尝试 download 一份 wheel ==="
mkdir -p /tmp/rknnwheel
~/venvs/rknn/bin/pip download rknn-toolkit2==2.5.0 -d /tmp/rknnwheel --no-deps 2>&1 | tail -15
ls -lh /tmp/rknnwheel/
