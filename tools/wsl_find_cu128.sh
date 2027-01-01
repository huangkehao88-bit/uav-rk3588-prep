#!/bin/bash
# 找真正提供 cu128 wheel 的源
echo "=== 1. 阿里云 pytorch-wheels 有没有 cu128 ==="
for u in \
  "https://mirrors.aliyun.com/pytorch-wheels/cu128/" \
  "https://mirrors.aliyun.com/pytorch-wheels/cu128/torch_stable.html" \
  "https://mirrors.aliyun.com/pytorch-wheels/" ; do
  code=$(curl -s -o /dev/null -w "%{http_code}" --max-time 12 "$u" 2>/dev/null)
  echo "  $code  $u"
done

echo ""
echo "=== 2. 中科大 ==="
for u in \
  "https://mirrors.ustc.edu.cn/pytorch-wheels/cu128/torch_stable.html" \
  "https://mirrors.ustc.edu.cn/pytorch-wheels/" ; do
  code=$(curl -s -o /dev/null -w "%{http_code}" --max-time 12 "$u" 2>/dev/null)
  echo "  $code  $u"
done

echo ""
echo "=== 3. 官方 cu128 index ==="
code=$(curl -s -o /dev/null -w "%{http_code}" --max-time 15 "https://download.pytorch.org/whl/cu128/torch/" 2>/dev/null)
echo "  $code  https://download.pytorch.org/whl/cu128/torch/"

echo ""
echo "=== 4. 官方源测速（下 5MB 试）==="
timeout 30 curl -o /dev/null -w "  速度: %{speed_download} B/s  下载: %{size_download} 字节\n" \
  --max-time 25 -r 0-5000000 \
  "https://download.pytorch.org/whl/cu128/torch-2.7.0%2Bcu128-cp310-cp310-linux_x86_64.whl" 2>&1

echo ""
echo "=== 5. SJTU 的 cu128 目录里到底是什么 CUDA ==="
curl -s --max-time 20 "https://mirror.sjtu.edu.cn/pytorch-wheels/cu128/torch_stable.html" 2>/dev/null | grep -oE 'torch-2\.7\.0[^"<]*\.whl' | head -5

echo ""
echo "=== 6. 官方 index 里 cp310 的 torch 2.7/2.8/2.9 ==="
curl -s --max-time 25 "https://download.pytorch.org/whl/cu128/torch/" 2>/dev/null | grep -oE 'torch-2\.[789]\.[0-9]+\+cu128-cp310[^"<]*\.whl' | head -8
