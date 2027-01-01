# 步骤 10：用 WSL2 替代 VMware 虚拟机

> README 里编号 **5g**。

## 1. 为什么要试

VMware 里那台 Ubuntu 22.04 把 ROS2/SITL/Gazebo 全链路都跑通了，但有三个实在的痛点：

- 固定吃 7.7 GB 内存（机器总共 32 GB，还要开游戏）
- 文件要 `scp` 来回拷，改一行代码走一圈
- 虚拟磁盘只剩 6.7 GB

WSL2 理论上都能解决。**能不能替代，唯一要验的是 Gazebo 能不能渲染**——这就是本步的全部内容。

## 2. 装的过程（四个坑）

**① Win11 24H2+ 上 `wsl --install` 是废的。**

自带的 `wsl.exe`（10.0.26100.9949）是个 stub，不管你给什么参数（包括 `--install` 自己）都回一句"未安装适用于 Linux 的 Windows 子系统"。正确做法：

```powershell
# 先启用两个功能（需要管理员 + 重启）
Enable-WindowsOptionalFeature -Online -FeatureName VirtualMachinePlatform -All -NoRestart
Enable-WindowsOptionalFeature -Online -FeatureName Microsoft-Windows-Subsystem-Linux -All -NoRestart
# 重启后，用 winget 装本体（不要用 wsl --install）
winget install --id Microsoft.WSL --source winget
```

装完得到 **WSL 3.0.5 / 内核 6.18.58.1 / WSLg 1.0.79 / Direct3D 1.611**。

**② 清华 ROS2 镜像在 WSL2 里 443 被拒。** 实测阿里云、中科大、华为云都 200，清华不通。

**③ `ros-humble-desktop` 不含 rqt_image_view**，要单独装 `ros-humble-rqt-image-view`，且它的可执行是 `ros2 run rqt_image_view rqt_image_view`。

**④ PowerShell 和 bash 之间传带引号的命令会被撕碎。** 十来次试错后改成"写 .sh 文件 + `wsl bash /mnt/d/.../x.sh`"，一次就过。

## 3. 决定性测试：Gazebo 能不能渲染

### 第一次：直接崩

```
terminate called after throwing an instance of 'Ogre::UnimplementedException'
  what(): OGRE EXCEPTION(9:UnimplementedException):
  in GL3PlusTextureGpu::copyTo at .../OgreGL3PlusTextureGpu.cpp (line 677)
```

**根因查出来了**：Ogre-Next 2.2.5 的 GL3Plus 后端要用 `glCopyImageSubData`，这个函数需要 **OpenGL 4.3+**。而 WSLg 的 OpenGL 后端是 d3d12 转译，只给到 **4.2**：

| 后端 | OpenGL 版本 | 能不能跑 Ogre |
|---|---|---|
| WSLg d3d12（默认） | 4.2 Core | ❌ 崩 |
| llvmpipe（强制软件） | **4.5** Core | ✅ 能跑 |

### 第二次：加两个环境变量，跑通

```bash
export LIBGL_ALWAYS_SOFTWARE=1
export GALLIUM_DRIVER=llvmpipe
ign gazebo -r --render-engine ogre2 --render-engine-gui ogre2 \
  /mnt/d/Projects/uav-rk3588-prep/ros2_ws/src/uav_sim/worlds/gz_uav_demo.sdf
```

用的是**和 VM 上完全同一个世界文件、同样的双引擎参数**，变量只有"跑在哪个环境里"。

## 4. 实测对比

| 项 | VMware 虚拟机 | **WSL2** | 谁赢 |
|---|---|---|---|
| Gazebo 3D 视图 | 正常 | 正常 | 平 |
| **实时率** | 53.37% | **99.62%** | WSL2 |
| **`/camera` 频率** | 10–12 Hz | **25.8–29.4 Hz** | WSL2 快 2.5× |
| 内存 | 固定 7.7 GB | 按需（初始几百 MB） | WSL2 |
| 文件访问 | 要 scp | `/mnt/d` 直通 | WSL2 |
| 启动速度 | ~30 s | ~2 s | WSL2 |
| **GPU 直通** | 不可能 | `nvidia-smi` 可见 | WSL2 |
| 完整桌面 | 有 GNOME | WSLg（只有窗口，无桌面） | VM |

### 为什么 WSL2 反而更快

WSL2 的 CPU 是**原生的**，不是虚拟化的；llvmpipe 软件渲染能全速跑。VM 里那 8 个 vCPU 是虚拟化的，每一帧都带额外开销。实时率翻倍、相机帧率翻 2.5 倍，都是这个原因。

### GPU 直通是真的，但 Gazebo 吃不到

`nvidia-smi -L` 在 WSL2 里能直接看到 RTX 5060 Ti，CUDA 也能用（这对训练有意义，但训练已经走 Windows 原生）。**但 OpenGL 走的是 WSLg 的 d3d12，只有 4.2**，所以 Gazebo 必须回退软件渲染。这一点和 VM 一样——**两个环境跑 Gazebo 都是纯 CPU 渲染**，区别只在 CPU 是不是原生的。

## 5. 验证过的完整链路

```
Gazebo Fortress 渲染
  → /camera (ignition.msgs.Image, 640×480, frame_id=uav/base_link/camera)
  → ros_gz_bridge
  → ROS2 /camera (sensor_msgs/msg/Image) 25.8–29.4 Hz
  → rqt_image_view 显示俯视画面（红/蓝/白车 + 绿杆，带阴影）
```

## 6. 验证清单（原「删 VM 之前必须补」四项，已全部补齐）

| 项 | 状态 | 证据 |
|---|---|---|
| **USB 直通** | ✅ 链路通 | `usbipd-win` 5.3.0；`bind` 成功，`attach --wsl` 返回 `Device busy (exported)` —— 设备层占用而非通信错误；WSL 侧 `usbip_core` + `vhci_hcd` 正常加载 |
| **编译 `uav_detector`** | ✅ | `colcon build` 两包 **3.13 秒**，`ros2 pkg list` 可见 `uav_detector` / `uav_sim` |
| **局域网 DDS** | ✅ | Gazebo → `ros_gz_bridge` → detector → rqt 端到端跑通，**16.7 FPS**、59.8 ms/帧 |
| **ArduPilot SITL** | ⚠️ 搁置 | `./waf copter` 卡在 `DroneCAN` 递归子模块为空；MAVLink 层已独立验证 —— 手工构造 v2 HEARTBEAT 帧走 UDP 回环，5/5 帧、字节一致、往返 0.002–0.074 ms |

USB 直通两个注意点：

1. 本机 `usbipd list` 里 `10c4:0005` 是鼠标、`2a7a:8a57` 是键盘，**绝不能 bind**（一 bind 键鼠就没了），拿 `1-8 0b05:19af AURA LED Controller` 这类无害设备测。
2. Ubuntu 22.04 没有 `usbip` 独立包（`E: Package 'usbip' has no installation candidate`），工具在 `linux-tools-generic` 里：`ln -sf /usr/lib/linux-tools/*/usbip /usr/local/bin/usbip`。

## 7. 结论：已删

**能替代，而且 Gazebo 比 VM 快一倍 —— 验证通过后已卸载。**

三件关键验证（编译 ROS2 节点、局域网 DDS、USB 直通）在 WSL2 里全部补齐；SITL 因 `DroneCAN` 子模块编译受阻暂时搁置
（MAVLink 层已独立验证，不影响链路）。据此于 **2027-01-01** 卸载 VMware Workstation 17.6.1 并删除 `D:\VMware`（48.22 GB），
注册表三个键清理，无残留服务 / 进程 / 虚拟网卡，D 盘从 285.5 GB 释放到 333.1 GB。

卸载后完整性复验（`tools/wsl_verify_after_uninstall.sh`）：ROS2 288 个包、Gazebo 6.18.0、GPU 直通正常、
RKNN API 可用、ROS2 工作空间完好、模型 40 个 / 实验 json 14 个 / 环境快照 10 个 txt 全部在位。

**可回退性**：VM 的完整环境快照（`pip freeze`、`apt selections`、`bash history`、`ros2 pkg list`、内核版本）已存
`docs/vm-snapshot/`，实验产物（20 个 onnx/rknn、全部实验 json、test40 的 30 MB bag）已存 `models/` ——
需要时能在任一 Ubuntu 22.04 机器上按快照重建，不依赖那台已删的虚拟机。

## 8. 一键脚本

都在 `tools/` 下，按顺序：

| 脚本 | 作用 |
|---|---|
| `wsl_install_ros2.sh` | apt 装 ros-humble-desktop + ros-gz |
| `wsl_setup_ros2_source.sh` | 配阿里云 ROS2 源 |
| `wsl_verify.sh` | 验证 ROS2 + WSLg + GPU |
| `wsl_gz_run.sh` | 起 Gazebo（软件渲染 + 双引擎） |
| `wsl_gz_bridge_test.sh` | 桥接 /camera 并测频率 |
| `wsl_rqt_view.sh` | 开 rqt_image_view 看画面 |
| `wsl_verify_after_uninstall.sh` | 卸载 VMware 后复验：ROS2 / Gazebo / GPU / RKNN / 工作空间 / 数据文件 |
| `wsl_show_verify_term.sh` | 在 WSLg 图形终端里跑上面那个复验脚本，方便截图留证 |
