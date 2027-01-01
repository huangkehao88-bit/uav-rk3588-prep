#!/bin/bash
echo "=== 1. 创建 /run/user/1000 ==="
mkdir -p /run/user/1000
chown hkh:hkh /run/user/1000
chmod 700 /run/user/1000
ls -ld /run/user/
ls -ld /run/user/1000
echo ""
echo "=== 2. 写进 boot 脚本（每次启动都要有）==="
if ! grep -q "run/user/1000" /usr/local/bin/wsl-boot.sh; then
  python3 - <<'PY'
p = "/usr/local/bin/wsl-boot.sh"
s = open(p).read()
inject = """
# 0. 用户 runtime 目录（关掉 systemd 后 logind 不再管，必须自己建）
mkdir -p /run/user/1000
chown hkh:hkh /run/user/1000
chmod 700 /run/user/1000
"""
s = s.replace("# 1. 系统 dbus", inject + "\n# 1. 系统 dbus")
open(p, "w").write(s)
print("已注入")
PY
fi
grep -A4 "用户 runtime" /usr/local/bin/wsl-boot.sh | head -6
echo ""
echo "=== 3. 重建目录结构 ==="
mkdir -p /run/user/1000/dconf /run/user/1000/pulse
chown -R hkh:hkh /run/user/1000
ls -la /run/user/1000/ | head -6