#!/bin/bash
# 阿里云 cu128 目录里 torch 都有哪些版本
echo "=== torch 各版本（去重）==="
curl -s --max-time 30 "https://mirrors.aliyun.com/pytorch-wheels/cu128/" 2>/dev/null \
  | grep -oE 'torch-[0-9]+\.[0-9]+\.[0-9]+' | sort -uV | tail -15

echo ""
echo "=== cp310 x86_64 的 torch（任意版本）==="
curl -s --max-time 30 "https://mirrors.aliyun.com/pytorch-wheels/cu128/" 2>/dev/null \
  | grep -oE 'torch-[0-9.]+[^"]*cp310[^"]*x86_64\.whl' | sort -u | tail -8

echo ""
echo "=== 试试其他国内镜像的 cu128 ==="
for host in mirrors.tuna.tsinghua.edu.cn mirrors.nju.edu.cn mirrors.bfsu.edu.cn mirrors.huaweicloud.com; do
  u="https://$host/pytorch-wheels/cu128/"
  code=$(curl -s -o /dev/null -w "%{http_code}" --max-time 10 "$u" 2>/dev/null)
  echo "  $code  $u"
done

echo ""
echo "=== 华为云 repo 里有没有 torch 2.7 的 cu128 ==="
curl -s --max-time 20 "https://repo.huaweicloud.com/repository/pypi/simple/torch/" 2>/dev/null \
  | grep -oE 'torch-2\.[78]\.[0-9][^"]*cp310[^"]*whl' | head -5
