#!/bin/bash
rm -f /tmp/dpkg4.log /tmp/dpkg4.rc
export DEBIAN_FRONTEND=noninteractive
export APT_LISTCHANGES_FRONTEND=none
nohup bash -c 'dpkg --configure -a > /tmp/dpkg4.log 2>&1; echo $? > /tmp/dpkg4.rc' > /dev/null 2>&1 &
for i in $(seq 1 22); do
  [ -f /tmp/dpkg4.rc ] && break
  sleep 10
done
echo "=== 退出码 ==="
cat /tmp/dpkg4.rc 2>/dev/null || echo "(仍在跑)"
echo "=== 半装包 ==="
dpkg -l 2>/dev/null | grep -c '^i[UF]' || echo 0
echo "=== 日志尾 10 ==="
tail -10 /tmp/dpkg4.log 2>/dev/null