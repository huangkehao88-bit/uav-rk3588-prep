#!/bin/bash
echo "=== 1. 停服务 ==="
pkill -9 -x xrdp 2>/dev/null
pkill -9 -x xrdp-sesman 2>/dev/null
pkill -9 -u hkh -f "xfce4-session|xfwm4|xfdesktop" 2>/dev/null
pkill -9 -f "Xorg :10" 2>/dev/null
sleep 2
echo "=== 2. 重建 /run/xrdp 并修权限 ==="
rm -rf /run/xrdp
mkdir -p /run/xrdp/sockdir
chown -R root:root /run/xrdp
chmod 755 /run/xrdp
chmod 1777 /run/xrdp/sockdir
ls -ld /run/xrdp /run/xrdp/sockdir
rm -f /tmp/.X10-lock /tmp/.X11-unix/X10 2>/dev/null
echo ""
echo "=== 3. 启动 ==="
/usr/sbin/xrdp-sesman
sleep 2
/usr/sbin/xrdp
sleep 3
pgrep -a -x xrdp
pgrep -a -x xrdp-sesman
ss -tln 2>/dev/null | grep 3390
echo ""
echo "=== 4. sockdir 内容（启动后）==="
ls -la /run/xrdp/sockdir/
echo ""
echo "=== 5. 写进 boot 脚本 ==="
if ! grep -q "1777" /usr/local/bin/wsl-boot.sh; then
python3 - <<'PY'
p = "/usr/local/bin/wsl-boot.sh"
s = open(p).read()
add = """
# xrdp socket 目录必须 1777，否则用户进程无法创建 socket（画面传不出来）
mkdir -p /run/xrdp/sockdir
chown root:root /run/xrdp/sockdir
chmod 1777 /run/xrdp/sockdir
"""
if "xrdp socket 目录必须 1777" not in s:
    s = s.replace("xrdp-sesman", add + "\nxrdp-sesman", 1)
    open(p, "w").write(s)
    print("已注入")
PY
else
  echo "已存在"
fi
grep -A3 "1777" /usr/local/bin/wsl-boot.sh | head -5