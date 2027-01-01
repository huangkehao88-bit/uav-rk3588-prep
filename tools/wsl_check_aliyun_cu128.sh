#!/bin/bash
# 查看阿里云 pytorch-wheels/cu128 目录里到底有哪些 torch wheel
echo "=== 阿里云 cu128 目录里 torch 2.7/2.8/2.9 的 cp310 x86_64 wheel ==="
curl -s --max-time 30 "https://mirrors.aliyun.com/pytorch-wheels/cu128/" 2>/dev/null \
  | grep -oE 'torch-2\.[789]\.[0-9]+\+cu128-cp310-cp310-manylinux[^"]*x86_64\.whl' \
  | sort -u | head -10

echo ""
echo "=== 目录条目总数 ==="
curl -s --max-time 30 "https://mirrors.aliyun.com/pytorch-wheels/cu128/" 2>/dev/null | grep -c "\.whl"

echo ""
echo "=== 前 10 个文件名样本 ==="
curl -s --max-time 30 "https://mirrors.aliyun.com/pytorch-wheels/cu128/" 2>/dev/null \
  | grep -oE '[a-zA-Z0-9_.+-]+\.whl' | head -10
