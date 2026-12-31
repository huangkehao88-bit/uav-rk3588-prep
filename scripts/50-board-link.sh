#!/usr/bin/env bash
# 板子联动准备：让这台 Ubuntu（虚拟机）能和 RK3588 双向通信。
# 先在 VM 里跑通它，板子到手后只改一个变量 BOARD_IP。
#
# 用法：
#   bash 50-board-link.sh                    # 装工具 + 生成 key + 写 ssh 别名
#   BOARD_IP=192.168.133.50 bash 50-board-link.sh
#   bash 50-board-link.sh --sync   <本地目录> <远端目录>   # 推一次（= brd-sync）
#   bash 50-board-link.sh --shell                          # 直接登板子
set -euo pipefail

BOARD_IP="${BOARD_IP:-192.168.133.50}"
BOARD_USER="${BOARD_USER:-orangepi}"
BOARD_NAME="${BOARD_NAME:-board}"
SSH_DIR="${HOME}/.ssh"
KEY="${SSH_DIR}/id_ed25519"
BIN="${HOME}/bin"

ensure_tools() {
  echo "==> [1/5] 装联调工具"
  sudo apt update
  sudo apt install -y openssh-client openssh-server rsync sshfs \
    nmap arp-scan picocom net-tools iputils-ping curl
  # 本机也开 sshd：方便从宿主机（Windows）直接 SSH 进虚拟机
  sudo systemctl enable --now ssh 2>/dev/null || sudo systemctl enable --now sshd 2>/dev/null || true
  echo "  虚拟机自身 ssh 已开（宿主机可 ssh ${USER}@<VM-IP>）"
  ip -4 addr show scope global | awk '/inet /{print "  VM IP:", $2}'
}

ensure_key() {
  echo "==> [2/5] 生成 SSH key（已有则跳过）"
  mkdir -p "${SSH_DIR}" "${BIN}"
  chmod 700 "${SSH_DIR}"
  if [ ! -f "${KEY}" ]; then
    ssh-keygen -t ed25519 -N '' -C "${USER}@$(hostname)-vm" -f "${KEY}"
  else
    echo "  已存在 ${KEY}，跳过"
  fi
  echo "  公钥（板子到手后 ssh-copy-id 用，无需手动贴）："
  sed 's/^/    /' "${KEY}.pub"
}

write_ssh_config() {
  echo "==> [3/5] 写 ~/.ssh/config 别名 ${BOARD_NAME} → ${BOARD_USER}@${BOARD_IP}"
  touch "${SSH_DIR}/config"
  chmod 600 "${SSH_DIR}/config"
  if grep -q "^Host ${BOARD_NAME}\$" "${SSH_DIR}/config"; then
    echo "  别名已存在，跳过（要改 IP 请手动编辑 ${SSH_DIR}/config）"
  else
    cat >> "${SSH_DIR}/config" <<EOF

Host ${BOARD_NAME}
    HostName ${BOARD_IP}
    User ${BOARD_USER}
    IdentityFile ${KEY}
    ServerAliveInterval 30
    StrictHostKeyChecking accept-new
EOF
  fi
}

write_helpers() {
  echo "==> [4/5] 写两个小工具到 ${BIN}"
  cat > "${BIN}/brd" <<'EOF'
#!/usr/bin/env bash
# 登板子：brd                 → 交互 shell
#            brd '<命令>'      → 远程执行
set -euo pipefail
if [ $# -eq 0 ]; then exec ssh board; fi
exec ssh board "$@"
EOF

  cat > "${BIN}/brd-sync" <<'EOF'
#!/usr/bin/env bash
# 把本地目录推到板子并（可选）在板子上构建
#   brd-sync ~/uav_ws/src/detector/          → 推到 ~/uav_ws/src/detector/
#   brd-sync ./detector/ ~/uav_ws/src/detector/ && brd 'cd ~/uav_ws && colcon build'
set -euo pipefail
SRC="${1:?用法: brd-sync <本地目录> [远端目录]}"
DST="${2:-~/$(basename "${SRC%/}")/}"
rsync -avz --delete \
  --exclude '.git' --exclude '__pycache__' --exclude 'build' --exclude 'install' \
  --exclude 'log' --exclude '.venv' \
  "${SRC}" "board:${DST}"
echo "已同步 ${SRC} → board:${DST}"
EOF

  chmod +x "${BIN}/brd" "${BIN}/brd-sync"
  if ! echo "${PATH}" | grep -q "${BIN}"; then
    grep -q 'export PATH="$HOME/bin:$PATH"' "${HOME}/.bashrc" || \
      echo 'export PATH="$HOME/bin:$PATH"' >> "${HOME}/.bashrc"
    echo "  已把 ~/bin 加进 PATH（新终端生效，或 source ~/.bashrc）"
  fi
}

hint() {
  echo "==> [5/5] 检查板子是否在线"
  if ping -c 2 -W 1 "${BOARD_IP}" >/dev/null 2>&1; then
    echo "  ${BOARD_IP} 可达"
    if timeout 5 bash -c "cat < /dev/null > /dev/tcp/${BOARD_IP}/22" 2>/dev/null; then
      echo "  22 端口开着 → 执行一次 ssh-copy-id 就能免密："
      echo "    ssh-copy-id -i ${KEY}.pub ${BOARD_USER}@${BOARD_IP}"
    else
      echo "  ⚠ 22 端口不通：板子可能没装 openssh-server（串口进去装）"
    fi
  else
    echo "  ⚠ 板子还不在线（还没买/还没上电/不在同网段），这很正常"
    echo "    板子到手后：① 确认同一局域网 ② 改 ~/.ssh/config 里的 HostName"
    echo "    扫一遍局域网看看有没有新设备："
    echo "      sudo nmap -sn \$(ip -4 -o addr show scope global | awk '{print \$4}' | head -1)"
  fi
  cat <<'TIP'

完成。常用命令：
  brd                                 登板子
  brd 'cat /sys/kernel/debug/rknpu/version'     看 NPU 驱动版本
  brd-sync ~/uav_ws/src/detector/ ~/uav_ws/src/detector/
  scp model.rknn board:~/models/      推模型
  sshfs board:~ ~/mnt/board            把板子文件系统挂到本地（改文件立即生效）

注意：虚拟机网络模式要改成「桥接」，否则板子连不进来。
详见 docs/board-workflow.md 第 2 节。
TIP
}

case "${1:-}" in
  --sync)   shift; exec "${BIN}/brd-sync" "$@";;
  --shell)  exec ssh "${BOARD_NAME}";;
  "")       ensure_tools; ensure_key; write_ssh_config; write_helpers; hint;;
  *)        echo "未知参数 $1，用法见文件头注释"; exit 1;;
esac
