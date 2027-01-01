#!/bin/bash
# WSL2 下无 systemd 时，xrdp 会话要能出图形，必须满足两个前提：
#   1. /run/xrdp/sockdir 权限 1777（否则用户进程建不了 socket，画面永远传不到客户端）
#   2. /run/user/1000 存在（否则 dconf/portal 全废）
# 本脚本负责在每次 WSL 启动时把这些准备好，并拉起 dbus + xrdp。
set -u
LOG=/var/log/wsl-boot.log
exec >>"$LOG" 2>&1
echo "===== boot $(date) ====="

# 0. 用户 runtime 目录（关掉 systemd 后 logind 不再管，必须自己建）
mkdir -p /run/user/1000
chown hkh:hkh /run/user/1000
chmod 700 /run/user/1000

# 1. 系统 dbus
mkdir -p /run/dbus
if [ ! -S /run/dbus/system_bus_socket ]; then
  dbus-daemon --system --fork || dbus-daemon --system --config-file=/usr/local/etc/dbus-standalone.conf --fork
fi
sleep 1
dbus-send --system --type=method_call --dest=org.freedesktop.DBus / org.freedesktop.DBus.ListNames >/dev/null 2>&1 \
  && echo "dbus OK" || echo "dbus FAIL"

# 2. xrdp socket 目录必须 1777，否则用户进程无法创建 socket（画面传不出来）
mkdir -p /run/xrdp/sockdir
chown root:root /run/xrdp/sockdir
chmod 1777 /run/xrdp/sockdir

# 3. xrdp
rm -f /run/xrdp/*.pid 2>/dev/null
/usr/sbin/xrdp-sesman
sleep 1
/usr/sbin/xrdp
sleep 1
echo "xrdp: $(pgrep -x xrdp | tr '\n' ' ')  sesman: $(pgrep -x xrdp-sesman | tr '\n' ' ')"
echo "===== boot done ====="