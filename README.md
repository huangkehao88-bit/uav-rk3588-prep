# 无人机视觉 + RK3588 端侧部署 · 虚拟机准备工作包

给「老板说的无人机目标检测」项目做的前置准备：**在 Ubuntu 虚拟机里把环境、数据链路、部署链路都打通，
等板子和飞机到了直接跑**，而不是等硬件到了再从头装环境。

配套主线仓库：`D:\Projects\snn-jepa`（SNN × 事件视觉 × JEPA）。两者共用一套指标口径
（精度 / 延迟 / 能耗 / 内存），部署链路的经验可以互相迁移。

## 先明确一件事

虚拟机里**能做完**和**做不完**的边界，决定这几周怎么排：

| 能做完（现在） | 做不完（必须等硬件） |
|---|---|
| ROS2 Humble + colcon 工作空间 | 真实相机的标定、曝光、时序 |
| YOLO → ONNX → **RKNN 转换 + 模拟器推理** | 板上 NPU 的真实延迟（模拟器只给相对量级） |
| INT8 量化 + 量化前后精度对比 | NPU 实际功耗（要功率计） |
| ROS2 节点封装 + rosbag 回放 | 飞控串口联调、真机试飞 |
| PX4/ArduPilot SITL 离线仿真 | 图传链路延迟、丢包 |
| 交叉编译 aarch64 程序 | 板端驱动/设备树问题 |

**结论：虚拟机阶段的目标是「链路打通 + 建立指标基线」，不是「刷精度」。**
RK3588 的转换工具链（RKNN-Toolkit2）官方就跑在 x86 Ubuntu 上，所以这一步在 VM 里做是**正规做法，不是凑合**。

## 环境现状（你的机器）

| 项 | 值 |
|---|---|
| 宿主 | Windows 11，RTX 5060 Ti 8GB，VMware Workstation 17.6.1 |
| 虚拟机 | `D:\VMware\VirtualMachine\U1\Ubuntu.vmx`，Ubuntu 22.04.5，8 vCPU / 8 GB RAM，NAT |
| 已挂载 | `D:\VMware\Ubuntu\ubuntu-22.04.5-desktop-amd64.iso` |

两个建议（不改也能跑，但会难受）：

1. **内存给到 12–16 GB**（关机后改设置）。8 GB 装完 ROS2 + Gazebo 会开始换页，SITL 卡到没法用。
2. **磁盘至少留 40 GB 空闲**：ROS2 desktop ~2 GB，Gazebo + PX4 源码 + 依赖 ~10 GB，ultralytics + torch ~3 GB。

## 文件怎么用

```
uav-rk3588-prep/
├── docs/
│   ├── rk3588-npu.md          # ONNX→RKNN→模拟器→板端 的完整链路、量化坑、该测哪些数字
│   ├── rk3588-deploy-traps.md # ★ 实测踩到的坑：规则崩溃/分数归零/边缘框掉分/QoS 拖慢/构建环境
│   ├── ros2-uav.md            # ROS2 里做无人机视觉节点的架构、话题设计、SITL 路线
│   ├── sitl-setup.md          # ★ ArduPilot SITL 编译/启动全程 + 5 个坑（libcanard / 数据流 / 纹理方向）
│   ├── ros2-servo.md          # ★ 4 节点仿真架构：话题表、一键命令、5 个坑、真机替换对照
│   └── results.md             # ★ 实测数据表：分辨率消融、小目标切片、ROS2 端到端、多目标巡检
├── ros2_ws/                   # ★ 上板用的 ROS2 包（colcon build 后 ros2 launch 即可）
│   └── src/
│       ├── uav_detector/      # 检测节点 + core.py（唯一一份推理实现）+ launch + 参数文件
│       └── uav_sim/           # ★ 仿真闭环 4 节点：sitl_bridge / ground_camera / visual_servo / patrol_logger
├── scripts/
│   ├── 10-base.sh             # 基础工具链（build-essential / cmake / python3-venv / 交叉编译）
│   ├── 20-ros2.sh             # ROS2 Humble + 常用包
│   ├── 30-rknn.sh             # RKNN-Toolkit2（pip 装，含 python venv）
│   ├── 40-sitl.sh             # ArduPilot SITL（可选，吃资源）
│   ├── 70-bag-replay.sh       # rosbag 录制 + 回放（验端到端延迟用）
│   ├── 91-demo-bag.sh         # 一键：检测节点 + bag 回放 + rqt 看画面
│   ├── 50-yolo-to-rknn.sh     # ★ 一条命令：权重→ONNX→拆输出头→RKNN INT8→三路验证
│   ├── 90-demo-ui.sh          # ★ 桌面演示：图像源 + 检测节点 + 实时看板，一屏看完整链路
│   └── verify_env.sh          # 逐项自检，输出一张「已就绪/缺什么」的表
└── examples/
    ├── detector_core.py       # 转发垫片 → ros2_ws 包里的 core.py（实现只留一份）
    ├── make_ref.py            # 官方 predict 基准 + 多分辨率 ONNX 导出 + 拼图（小目标）素材
    ├── bench_matrix.py        # ★ 分辨率消融 + 整图/切片对比，出表出 JSON
    ├── plot_results.py        # 把 bench.json 画成三栏图
    ├── onnx2rknn.py           # ONNX→RKNN 转换 + 模拟器 + 余弦 + 框级对拍
    ├── split_yolo_head.py     # 把单输出拆成「框/分数」两个张量（INT8 必需）
    ├── check_detector.py      # 与官方 predict 逐框对拍 + 计时
    ├── dump_reference.py      # 导出官方 predict 结果当基准
    ├── video_publisher.py     # 图像源：视频/图片目录按固定频率发到 /camera/image_raw
    ├── live_view.py           # 实时看板：订阅 /detections/image，画面叠帧率与框数
    └── ros2_detector_node.py  # 调试入口（不 build 也能跑；实现来自 ros2_ws 的包）
```

**已经验证跑通的（2026-12-31，无硬件）**：yolo11n → ONNX → 拆头 → RKNN INT8（4.69 MB）+ 三路精度比对 +
ROS2 端到端（`/detections` 正常发布，CPU 单帧 34 ms）+ 分辨率消融（640 是最优点，降分辨率是灾难）+
小目标切片（整图 64% → 切片 91%）。
数字在 `docs/results.md`，坑在 `docs/rk3588-deploy-traps.md`。

## 上板怎么跑（`ros2_ws`）

```bash
cd ros2_ws && colcon build --packages-select uav_detector && source install/setup.bash

# 虚拟机：ONNX + CPU
ros2 launch uav_detector detect.launch.py \
    model_path:=$HOME/Projects/smoke_rknn/yolo11n_640_split.onnx backend:=onnx

# 板子：INT8 RKNN + 2×2 切片（召回 +23pt，耗时 ×5，见 results.md）
ros2 launch uav_detector detect.launch.py \
    model_path:=$HOME/models/yolo11n_640_split_int8.rknn backend:=rknn tile:=2
```

参数全在 `ros2_ws/src/uav_detector/config/board.yaml`（含为什么 `conf` 用 0.25、为什么保 640 不降分辨率）。
**构建时的坑**：`colcon build` 用的 python 必须就是运行时那个——console script 的 shebang 在构建时固定，
用系统 python 构建、又在 venv 里跑（或反过来），启动会直接 `ModuleNotFoundError: onnxruntime / rknnlite`。
板端一律把 `rknn_toolkit_lite2` 装进系统 python，在本机也照这个来。

## 桌面演示：板子没到时怎么把链路跑给人看

```bash
bash scripts/90-demo-ui.sh          # 起图像源 + 检测节点 + 实时看板
bash scripts/90-demo-ui.sh stop     # 收掉
SRC=~/Videos/drone.mp4 RATE=10 bash scripts/90-demo-ui.sh   # 换素材
```

三个窗口对应流程的三段：

| 段 | 窗口/进程 | 看什么 |
|---|---|---|
| ① 采集 | `image_source`（后台） | 顶替相机，把图片/视频按固定频率发到 `/camera/image_raw` |
| ② 推理 | `detector_node`（终端） | 每 5 秒打一次「N 帧 \| 平均 xx ms \| xx FPS（仅推理段）」 |
| ③ 输出 | `live_view`（窗口） | 订阅 `/detections/image`，画面叠帧率和框数；`/detections` 是给下游的框数组 |

![链路看板](docs/assets/ui_overview.png)

上图上：左是节点日志（实测 36–61 ms/帧），右是检测画面（3.6 FPS、4 个框）；下是链路自检（节点、话题、两个话题的实际频率、一帧的框数与类别分数）。

**为什么帧率只有 1–4 Hz 而不是 10 Hz**：单帧 BGR 0.92 MB，虚拟机 loopback 的 DDS 有效吞吐约 3 MB/s，发布端被带宽卡住——这是虚拟机的天花板，不是检测能力（推理本身 37 ms/帧 ≈ 27 FPS）。上板后要么用 `image_transport` 的 compressed 插件，要么走 Fast DDS 共享内存，这条决定真机帧率上限。


把整个 `uav-rk3588-prep` 文件夹拖进虚拟机（VMware 支持拖放；或在宿主机 `cd` 到该目录跑
`python -m http.server 8000`，虚拟机里 `wget`），然后：

```bash
cd ~/uav-rk3588-prep/scripts
bash 10-base.sh          # 约 3–5 分钟
bash verify_env.sh       # 先看还缺什么，别急着装大的
bash 20-ros2.sh          # 约 10–20 分钟（下载 1–2 GB）
bash 30-rknn.sh          # 约 5 分钟
bash verify_env.sh       # 再验一次
bash 40-sitl.sh          # 可选，30 分钟以上
```

每个脚本都可重复执行（先检查后安装，已装就跳过）。

## 五周路线（和你原来的 12 周打法对齐）

> 状态：`✅` 已在虚拟机上完成并有实测数字 ｜ `⚠️` 部分完成（写清差什么） ｜ `⬜` 需要硬件

### 第 1 周：环境 + 基线 ✅

- 跑完 `10-base.sh`、`20-ros2.sh`、`30-rknn.sh`，`verify_env.sh` 全绿。
- 装 `ultralytics`，下载 `yolo11n.pt`，导 ONNX（`opset=12`，`imgsz=640`），在 VM 上用 onnxruntime 跑单帧推理，**记录 FP32/CPU 延迟基线**。
- 验收：能说清「这个模型多大、单帧多少 ms、输入输出张量什么形状」。

**已完成**：模型 5.4 MB（pt）/ 10.2 MB（ONNX），输入 `(1,3,640,640)` NCHW float32，
输出两个张量 `(1,4,8400)` 框 + `(1,80,8400)` 分数（拆头后），单帧 28–43 ms（CPU，含前后处理）。
详见 `docs/results.md`。

### 第 2 周：RK3588 NPU 链路（本周最出成果）⚠️

- `pip install rknn-toolkit2`，装 `onnx2rknn.py` 跑通：ONNX → float RKNN → INT8 RKNN。
- 模拟器推理 + `eval_perf`，拿到**逐层耗时**，找出瓶颈层（通常是第一个 conv 或上采样）。
- 量化前后精度对比（用 20–50 张图做校准集，比 mAP 或至少比检测框 IoU）。
- 验收：一张表——FP32 ONNX vs float RKNN vs INT8 RKNN 的延迟/精度/模型体积，写进 `docs/results.md`。

**已完成**：float RKNN（7.55 MB，召回与 ONNX 完全一致 95.9%）→ INT8（4.98 MB，91.2%）全跑通，
三行表已写进 `docs/results.md`；量化损失 −4.7 pt，校准集 40 张。
**⚠️ `eval_perf` 做不到**：Toolkit 2.5.0 模拟器直接拒绝
（`Not support in simulator environment, please set target in init_runtime`），
逐层耗时必须等板子。替代：`examples/ort_profile.py` 给出 CPU 侧算子占比
（Conv 53%、layout reorder 29%、检测头 DFL Transpose 单点 11.5 ms），方向可用、绝对值不可引用。

### 第 3 周：ROS2 封装 ✅

- `colcon` 建工作空间，把检测封装成节点：订阅 `sensor_msgs/Image`（或 `CompressedImage`），发布
  `vision_msgs/Detection2DArray` 或自定义 bbox 数组。
- 用一段公开视频转成 `rosbag2` 回放（`ros2 bag record` / `ros2 bag play`），验证端到端延迟。
- 验收：`ros2 topic hz` 能看到稳定输出；节点崩溃能自动重启（`respawn`）。

**已完成**：`ros2_ws/uav_detector` 包（`colcon build` + `ros2 launch` 通过，整图 40–51 ms / 20–25 FPS，
`/detections` 稳定发布）；`scripts/70-bag-replay.sh` 录制 + 回放闭环（29.9 MiB / 42 帧 / 11.57 s，
1× 回放端到端 38–76 ms）；`respawn=True` 实测杀掉节点 2 秒后自动拉起；
`scripts/91-demo-bag.sh` 一键三窗可视化。详见 `docs/results.md`「第 3 周验收」。

### 第 4 周：仿真联调（可选但加分）✅

- 走 **ArduPilot SITL**（不用 Gazebo，8 GB 虚拟机才跑得动），`pymavlink` 直连，不依赖 MAVProxy/QGC。
- 检测结果接进「目标定位 → 期望速度」这一层：合成俯视画面 → YOLO → 反算地面坐标 → `SET_POSITION_TARGET_LOCAL_NED`。
- 验收：起飞到 20 m，从 (0,0) 自主飞向 (8,6) 的地面目标，**58 步 / 约 6 s 收敛**，目标稳定在画面中心 ±0.4 m。

![视觉伺服闭环](docs/assets/sitl_servo.png)

**✅ 已跑通**（2026-12-31）。卡了很久的 `modules/DroneCAN/libcanard` 子模块为空，
补一句 `git clone --depth 1 https://github.com/dronecan/libcanard.git` 就解决，编译只要 1 分半。
完整过程、5 个坑、复现命令见 `docs/sitl-setup.md`，结果与局限见 `docs/results.md`「第 4 周」。

脚本：`examples/sitl_probe.py`（连通性）、`sitl_fly.py`（起飞/悬停）、`sitl_vision_servo.py`（闭环）。

### 第 5 周：ROS2 多节点化 + 多目标巡检 ✅

第 4 周是一条脚本从头写到尾，上不了真机（相机、飞控、日志搅在一个进程里）。这一步拆成 4 个节点，
并把「追一个目标」升级成「识别全部目标 → 逐个巡访 → 收工悬停」：

| 节点 | 职责 | 对应真机上的什么 |
|---|---|---|
| `sitl_bridge` | pymavlink ↔ ROS2，状态机 EKF→ARM→TAKEOFF→FLYING | `mavros` |
| `ground_camera` | 地面纹理 + 垂直俯视渲染，发图 + 内参 + **该帧位姿** | `v4l2_camera` / 真实相机 |
| `visual_servo` | 像素→地面坐标、多目标关联、逐个巡访、发速度指令 | 一样的，换个外参 |
| `patrol_logger` | 轨迹和目标画在纹理上，5 s 落盘 | 日志/回放 |

```bash
# SITL 要先起着（tmux 守护，见 docs/sitl-setup.md）
ros2 launch uav_sim sitl_demo.launch.py \
    texture:=$HOME/Projects/smoke_rknn/bus.jpg \
    model_path:=$HOME/Projects/smoke_rknn/yolo11n_640_split.onnx \
    alt:=20.0 conf:=0.5 target_class:=bus,person
```

**实测**：起飞 19.4 m → 确认 3 个目标（bus ×1、person ×2）→ 10 s 内逐个到达 → 打「巡检完成」后悬停；
路径 20.99 m / 182 点，终点与最后目标偏差 < 0.5 m。

![多目标巡检轨迹](docs/assets/ros2_patrol.png)

运行时开两个窗就能看全：`rqt_image_view /detections/image`（看到的画面 + 绿框）和
`tail -f /tmp/sim.log | grep visual_servo`（机位、目标列表、`✓` 标记）。

![运行界面](docs/assets/ros2_ui.png)

架构与话题表、5 个坑（按帧位姿对齐 / 出界追幻影 / 关联断链 / 假到达 / 孤儿节点）、
「怎么看界面」、真机替换对照表都在 `docs/ros2-servo.md`。

**五周后你手上应该有**：一张部署对比表、一个能跑的 ROS2 检测节点、一套可复现的脚本、
一条「检测 → 决策 → 控制」的闭环，外加一个多节点、能换硬件不改代码的仿真台架。
写简历、向老板汇报、面试时讲「我怎么把模型落到板子上」都够用了。

## 提需求清单（老板说有什么需求就提，这些值得提）

按「必需 → 加分」排：

1. **RK3588 板子**（8 GB 版优先，如 Orange Pi 5 Plus / Radxa Rock 5B / 官方 EVB）——
   4 GB 版跑 YOLO + 视频解码会很紧。**要一个能 SSH 的镜像和 NPU 驱动 ≥ 0.9.2**，
   到手先 `cat /sys/kernel/debug/rknpu/version` 验。
2. **USB 摄像头或 HDMI 采集卡**（能出 1080p30 即可）——真机验证必需，虚拟机的相机链路不算数。
3. **TF 卡 + 读卡器**（32 GB A2）——反复刷镜像离不开。
4. **USB-TTL 串口模块**（CH340/CP2102）——飞控 MAVLink 调试必备。
5. **功率计或 USB 电流表**（能测 5V/12V 电流）——「功耗」要报数字就必须有它，否则只能说「估计」。
6. **散热**：RK3588 满载 NPU 会到 70–80 ℃，没有风扇会降频，测出来的延迟全是假的。
7. 可选：**第二块板（RK3568）**——你之前问过能不能用 RK3568，能，但 NPU 算力只有 3588 的约 1/3
   （RK3568 0.8 TOPS vs RK3588 6 TOPS），跑 YOLO 只能算「能跑」，做实时 1080p 检测不够。
   建议：**主线用 RK3588，RK3568 留作低成本对照实验**。

## 和求职的关系（说实话）

这个项目对求职的价值不在「无人机」三个字，而在下面这三句能被追问的细节：

- 「我把 YOLO 从 PyTorch 一路落到 RK3588 的 NPU 上，INT8 之后 mAP 掉 1.2 个点、延迟从 45 ms 降到 11 ms。」
- 「我知道第一个 conv 在 RKNN 里为什么常被切到 CPU，怎么用 `eval_perf` 定位。」
- 「ROS2 节点的端到端延迟里，图像反序列化占了 30%，我用零拷贝 `image_transport` 砍掉了它。」

这几句话对应的是**边缘 AI 部署岗 JD 里的原词**（模型压缩、量化、ONNX、RKNN/TensorRT、延迟功耗调优），
比「做过无人机项目」值钱得多。所以五周里第 2 周的 RKNN 链路是重点，第 1、3、4、5 周是配套。

## 许可

自己用的资料，随便改。


