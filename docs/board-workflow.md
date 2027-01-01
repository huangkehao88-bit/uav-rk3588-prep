# 板子到手后怎么开发：三台机器的分工与连线

这份文档回答一个问题：**RK3588 是独立系统，那它和虚拟机、和我的电脑、和飞控到底是什么关系，
开发时到底在哪台机器上敲键盘。**

## 1. 角色分工（先背下来这张表）

| 机器 | 架构 / 系统 | 干什么 | 不干什么 |
|---|---|---|---|
| **你的 Windows 笔记本** | x86 / Windows 11 | 写文档、浏览、VS Code（Remote-SSH 客户端）、QGC 地面站 | 装不了 rknn-toolkit2；没有原生 Linux 工具链 |
| **Ubuntu 虚拟机** | x86 / Ubuntu 22.04 | ① ONNX→RKNN 转换 ② ROS2 开发与仿真（SITL） ③ 交叉编译 aarch64 ④ 装重依赖 | 不是最终运行环境，别在这上面“跑给别人看” |
| **RK3588 板子** | **arm64** / Ubuntu 或 Debian | 跑 `.rknn` 模型（NPU）、跑 ROS2 节点、连相机与飞控 | 不在这上面编译大项目（慢到怀疑人生） |
| 飞控（PX4/ArduPilot） | STM32 | 姿态环 400 Hz、电机输出、失控保护 | 不跑视觉，不算检测 |

**核心认知：板子是一台独立的 Linux 电脑，有 root、有 ssh、有自己的 IP。**
它和虚拟机之间没有任何“父子关系”，只是同一局域网里的两台机器。

## 2. 三条连接线（物理层）

```
        ┌──────────────── 局域网（路由器 / 交换机）────────────────┐
        │                                                        │
  Windows(192.168.133.5)   Ubuntu VM(192.168.133.x)   RK3588(192.168.133.50)
        │                          │                          │
        └──── SSH / VS Code ───────┘──── SSH / rsync / scp ───┘
                                                     │
                                              UART + MAVLink
                                                     ▼
                                              飞控（STM32）
```

### 2.1 虚拟机网络模式：必须从 NAT 改桥接

现在的 `Ubuntu.vmx` 里是 `ethernet0.connectionType = "nat"`：

| 模式 | VM → 板子 | 板子 → VM | 宿主机 → VM | 适用 |
|---|---|---|---|---|
| NAT | ✅ | ❌（需端口转发） | ❌（需端口转发） | 只想上网 |
| **桥接 Bridged** | ✅ | ✅ | ✅ | **和板子联调就选这个** |

改法：VMware 菜单 `虚拟机 → 设置 → 网络适配器 → 桥接模式（复制物理网络连接状态）`，
然后在 VM 里 `sudo dhclient` 拿新地址。桥接后 VM 就是局域网里一台普通机器。

> 校园网/单位网若开了 MAC 绑定或端口安全，桥接可能拿不到 IP。退路：
> ① 用 NAT + 端口转发（`[incomingtcp] 2222 = 192.168.94.128:22`，写进
> `C:\ProgramData\VMware\vmnetnat.conf`）；
> ② 板子用网线直连笔记本网口 + 手工配同网段静态 IP。

### 2.2 板子怎么找到 IP

拿不到 IP 时按顺序试：

```bash
# 1) 串口进系统看（最可靠）：USB-TTL 接 debug UART，115200 8N1
picocom -b 115200 /dev/ttyUSB0
# 进去后
ip a ; nmcli device status

# 2) 路由器后台看 DHCP 租约（设备名常见 orangepi / rockchip / radxa）

# 3) 局域网扫（装 nmap 后）
sudo nmap -sn 192.168.133.0/24
```

### 2.3 串口是最后的救命通道

板子起不来、SSH 连不上、镜像刷坏——只有串口能救。必备 USB-TTL（CH340/CP2102），
接线是 **TX↔RX 交叉、GND 共地，不要接 VCC**。

## 3. 开发工作流（代码写在哪）

### 3.1 推荐：代码放在板子上，用 Remote-SSH 编辑

```
Windows VS Code ──Remote-SSH──► orangepi@192.168.133.50:~/uav_ws
```

- 代码文件**物理上在板子的 ext4 上**，没有同步问题，改完直接 `colcon build`（板子上 build 小 Python 包可以）。
- 好处：改一行 → 立刻跑 → 立刻看延迟。调试视觉节点这是唯一舒服的方式。
- 注意：板子上 `pip install torch` 之类别做，重活留 x86。

### 3.2 备选：VM 里编辑 + rsync 推送

适合“一次推一大批文件”或板子网络不稳时：

```bash
rsync -avz --delete --exclude '.git' --exclude '__pycache__' \
      ~/uav_ws/src/detector/ board:~/uav_ws/src/detector/
ssh board 'cd ~/uav_ws && colcon build --packages-select detector'
```

`50-board-link.sh` 会给你一个 `brd-sync` 命令，就是上面这行的封装。

### 3.3 模型链路（跨机器的关键一步）

```bash
# ① VM 里转换（x86 才能跑 rknn-toolkit2）
source ~/venvs/rknn/bin/activate
python ~/Projects/uav-rk3588-prep/examples/onnx2rknn.py \
    --onnx yolo11n.onnx --out yolo11n_rk3588.rknn --platform rk3588 \
    --calib ~/datasets/calib_imgs --sim

# ② 推到板子
scp yolo11n_rk3588.rknn board:~/models/

# ③ 板子上测真实延迟（Python 版够刷精度，报性能用 C++ demo）
ssh board 'cd ~/uav_ws && python3 tools/bench_rknn.py ~/models/yolo11n_rk3588.rknn'
```

**这条 ①②③ 就是部署工作的日常**：改模型 → 转 → 推 → 量，来回几轮才有能用的数。

### 3.4 交叉编译（可选，但真机联调基本躲不掉）

板子上编译 C++ 慢，标准做法是在 x86 上编好再拷：

```bash
# VM 里
export CC=aarch64-linux-gnu-gcc CXX=aarch64-linux-gnu-g++
cmake -B build -DCMAKE_TOOLCHAIN_FILE=./cmake/aarch64.cmake
make -j$(nproc)
scp build/my_demo board:~/
```

对 RKNN 的 C++ demo，官方 `rknpu2/examples` 已经给了 CMake 配置，照抄即可。

## 4. 无人机怎么接进来

```
飞控（PX4/ArduPilot，STM32）
   │  UART + MAVLink，921600 8N1
   ▼
RK3588（ROS2）
   ├─ 相机 → 检测节点 → 目标框
   ├─ 目标跟踪 → 期望航向 / 云台角
   └─ /mavros/setpoint_raw/local → 发给飞控
   │  WiFi / 网线 / 4G
   ▼
你的电脑：SSH 看日志 + QGC 地面站（UDP 14550）
```

三条铁律：

1. **视觉不直接控电机。** 板子只发 setpoint / 模式切换，稳定由飞控保证。视觉一卡，飞控还能悬停。
2. **时间尺度差两个数量级。** 飞控 400 Hz 姿态环，视觉 15–30 FPS。所以视觉输出必须做限幅、限速、超时保护。
3. **联调顺序不能跳**：先 `mavros` 连通只读位姿 → 再发一条不致命的 offpoint（同时能一键切回 LOITER）→ 最后才试“跟着目标飞”。

### 端口 / 设备清单

| 链路 | 设备 / 端口 | 说明 |
|---|---|---|
| 板子 ↔ 飞控 | `/dev/ttyUSB0` 或 `/dev/ttyS3`，921600 | 板子 USB 口或排针 UART；`MAVROS fcu_url:=/dev/ttyUSB0:921600` |
| 板子 ↔ 相机 | `/dev/video0`，或 RTSP `rtsp://…` | USB 相机用 `v4l2_camera`；网络相机用 `gscam`/`ffmpeg` |
| 板子 ↔ 你的电脑 | `ssh` 22 端口 | 装 `openssh-server`，配 key 免密 |
| 你的电脑 ↔ 飞控 | UDP 14550 | QGC 走这个端口，可经板子转发（`mavproxy` 或 `socat`） |
| 板子 ↔ VM | `ssh` / `rsync` / `scp` | 桥接模式下直连；NAT 模式需端口转发 |

## 5. 虚拟机什么时候可以不开了

| 任务 | 需要 VM 吗 |
|---|---|
| 改板端 Python 节点（Remote-SSH） | 不需要 |
| 测板端延迟、看日志 | 不需要 |
| 改模型、重新量化、ONNX 转换 | **需要**（rknn-toolkit2 只发 Linux wheel） |
| 跑 ROS2 仿真 / SITL | 需要（或者放板子上跑，但板子更慢） |
| 交叉编译 aarch64 | 需要（VM 里工具链齐） |
| 一次性装一堆 apt 依赖 | 需要 |

**WSL2 能不能替代？** 能装 rknn-toolkit2，但 NPU 连板推理（adb 路径）和 USB 设备直通上坑更多。
结论：**先别换，VM 用着，等真被 WSL2 卡住再搬。**

## 6. 板子到手第一天的顺序（贴墙上）

```bash
# ① 串口进去，改密码、装 ssh、看 IP
sudo apt update && sudo apt install -y openssh-server rsync
ip a

# ② 电脑上生成 key（一次），把公钥推到板子
ssh-keygen -t ed25519 -C "$USER@laptop"        # 已有就跳过
ssh-copy-id orangepi@192.168.133.50

# ③ 配别名，以后一句 brd 就进去
cat >> ~/.ssh/config <<EOF
Host board
    HostName 192.168.133.50
    User orangepi
    ServerAliveInterval 30
EOF
ssh board 'uname -a && cat /sys/kernel/debug/rknpu/version'

# ④ 板端环境：lite2 + 依赖
ssh board 'sudo apt install -y python3-pip python3-opencv v4l-utils'
ssh board 'pip3 install rknn-toolkit-lite2 numpy'

# ⑤ 从 VM 推模型，测第一帧延迟
scp model.rknn board:~/models/ && ssh board 'python3 ~/bench.py ~/models/model.rknn'
```

## 7. 常见坑

| 现象 | 原因 | 处理 |
|---|---|---|
| `apt` 报 `Could not get lock /var/lib/dpkg/lock-frontend`（held by aptd） | 后台软件更新器占着锁 | `sudo pkill -9 aptd` → `sudo rm -f /var/lib/dpkg/lock* /var/lib/apt/lists/lock` → `sudo dpkg --configure -a` |
| `apt update` 报 `Network is unreachable`、日志里出现 `2402:...` | apt 优先走 IPv6，VMware NAT 只有 IPv4 | `sudo bash -c 'echo Acquire::ForceIPv4 true > /etc/apt/apt.conf.d/99ipv4'` |
| `xxx : not installable`（依赖找不到） | 上一次 `apt update` 失败，索引残缺 | 先修网络把 `apt update` 跑成功，再装；必要时 `sudo dpkg --configure -a` |
| 虚拟机里粘不了宿主机的复制内容 / 拖不进文件 | 没装 `open-vm-tools-desktop` | `sudo apt install -y open-vm-tools-desktop openssh-server && sudo reboot`；再检查 虚拟机→设置→选项→客户机隔离 里「复制粘贴」「拖放」是否勾选 |
| 虚拟机 ping 得通但 SSH 连不上 | 客户机没装 sshd | `sudo apt install -y openssh-server && sudo systemctl enable --now ssh` |
| 板子 ping 不通电脑，但电脑能 ping 板子 | VM 是 NAT 模式 | 改桥接 |
| `ssh` 卡住不返回 | 板子 IP 变了（DHCP） | 路由器里做 IP 绑定，或板子设静态 IP |
| 板子上 `pip install` 极慢 | 源在国外 | 换清华源：`-i https://pypi.tuna.tsinghua.edu.cn/simple` |
| `rknn_init` 失败 | 板上 NPU 驱动 < toolkit 版本 | `cat /sys/kernel/debug/rknpu/version`，刷官方镜像 |
| UART 无输出 | TX/RX 没交叉，或没共地 | 交换 TX/RX，接 GND |
| 板子跑半天后延迟变大 | 温控降频 | 加风扇，`cat /sys/class/thermal/thermal_zone0/temp` 监控 |
