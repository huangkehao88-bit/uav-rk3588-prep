#!/bin/bash
set +e
echo "===== xrdp-sesman 日志 ====="
sudo tail -40 /var/log/xrdp-sesman.log 2>/dev/null || echo "无此日志"
echo ""
echo "===== xrdp 日志 ====="
sudo tail -20 /var/log/xrdp.log 2>/dev/null || echo "无此日志"
echo ""
echo "===== hkh 的会话错误 ====="
ls -la /home/hkh/.xsession-errors 2>/dev/null && tail -20 /home/hkh/.xsession-errors
echo ""
echo "===== 会话文件 ====="
cat /home/hkh/.xsession
echo "--- 权限 ---"
ls -la /home/hkh/.xsession /home/hkh/.Xauthority 2>/dev/null
echo ""
echo "===== xrdp 进程 ====="
ps aux | grep -E "[x]rdp|[s]esman" | head -6
echo ""
echo "===== 用户能否本地启动 xfce（关键）====="
which startxfce4 xfce4-session
