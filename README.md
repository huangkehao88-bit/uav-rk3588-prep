# 无人机视觉感知 + RK3588 端侧部署

一套在航拍画面里**检出目标、跟上它、再把整条链路压进 RK3588 的 NPU** 的实现。
不是单点 demo：数据、模型、量化、ROS2 节点、仿真闭环、板端延迟，每一环都有能复现的脚本和实测数字。

早期在 VMware 里搭通，2027-01 整体迁到 WSL2，Gazebo 实时率从 53.37% 提到 99.62%。
迁移过程与实测对比见步骤 5g，**VM 时期的原始数据和截图一并保留**，作为「怎么走到这里」的演进记录。

配套主线仓库：`D:\Projects\snn-jepa`（SNN × 事件视觉 × JEPA）。两者共用一套指标口径
（精度 / 延迟 / 能耗 / 内存），部署链路的经验可以互相迁移。

## 这个仓库覆盖什么

三块咬在一起：

**视觉感知**。COCO 权重直接跑真实航拍图，召回只有 16.7%——目标太小，一辆车在原图里才 34×36 像素。
所以在 VisDrone 上重训做域适配，再叠小目标切片（整图 63.5% → 2×2 切片 90.6%，代价是 3.6–4.2 倍耗时），
上面再加一层跟踪和预测，让目标有稳定 ID、有尾迹、有下一帧位置。

**RK3588 端侧**。ONNX → RKNN 这条转换链，拆输出头避开"框坐标和类别分数共用 scale"这个能让分数整列归零的坑；
INT8 量化掉 4.7 个点，要一条条排出是校准集、阈值还是算子的问题。NPU 三核、RGA 硬件缩放、VPU 编码的位置都留好了。

**闭环验证**。ROS2 节点 + rosbag 回放，端到端延迟能拆成"推理占多少、图像传输占多少"；
SITL 里视觉伺服 58 步收敛，障碍避让的贴障余量从 −1.44 m 修到 +1.11 m；Gazebo 出真 3D 画面。

## 先明确一件事

没有硬件时**能做完**和**做不完**的边界，决定这几周怎么排：

| 能做完（现在） | 做不完（必须等硬件） |
|---|---|
| ROS2 Humble + colcon 工作空间 | 真实相机的标定、曝光、时序 |
| YOLO → ONNX → **RKNN 转换 + 模拟器推理** | 板上 NPU 的真实延迟（模拟器只给相对量级） |
| INT8 量化 + 量化前后精度对比 | NPU 实际功耗（要功率计） |
| ROS2 节点封装 + rosbag 回放 | 飞控串口联调、真机试飞 |
| PX4/ArduPilot SITL 离线仿真 | 图传链路延迟、丢包 |
| 交叉编译 aarch64 程序 | 板端驱动/设备树问题 |

这一阶段要的是链路能跑通、指标有个基线，不是刷精度。
RK3588 的转换工具链（RKNN-Toolkit2）官方就跑在 x86 Ubuntu 上，所以这一步在 x86 的 Ubuntu 里做是正规做法，不是凑合——早期是 VMware 里的 Ubuntu，现在是 WSL2 里的 Ubuntu，都是 x86。

## 环境现状（你的机器）

| 项 | 值 |
|---|---|
| 宿主 | Windows 11，i5-14600KF（20 逻辑核）/ 32 GB RAM，RTX 5060 Ti 8 GB（驱动 621.47） |
| Linux 环境 | **WSL2**，Ubuntu 22.04.5 LTS，内核 6.18.58.1-microsoft-standard-WSL2，用户 `hkh` |
| 图形 | WSLg（`DISPLAY=:0`）+ xfce4 桌面（xrdp 端口 3390）；`/mnt/d` 直通 Windows D 盘，不用传文件 |
| ROS2 | Humble（288 个包）+ Gazebo Fortress 6.18.0（命令是 `ign gazebo`）+ rqt_image_view |
| GPU | 直通正常，`nvidia-smi` 可见 5060 Ti；`~/venvs/gpu` 里 torch 2.7.0+cu128，`cuda available: True` |
| 量化 | `~/venvs/rknn`，rknn-toolkit2 2.5.0 + torch 2.4.0+cu121 |
| 磁盘 | C 盘剩 342.6 GB / D 盘剩 333.1 GB |
| **历史** | **VMware Workstation 17.6.1 已于 2027-01-01 卸载**，`D:\VMware` 48.22 GB 全删，D 盘释放 47.6 GB；VM 时期的实测数据与截图保留在步骤 5e / 5g |

两条仍然适用的：

1. **内存**：WSL2 按需占用，不像 VM 固定吃 7.7 GB；但跑 Gazebo + 检测节点 + rqt 时，宿主建议留 8 GB 以上可用。
2. **磁盘**：WSL 虚拟盘上限 1007 GB、当前用 38 GB，够用；大头是两个 venv（`~/venvs/gpu` 6.5 GB、`~/venvs/rknn` 5.6 GB）。

## 做到哪了

[`ROADMAP.md`](ROADMAP.md) 是唯一的状态来源：按阶段列出每一条做没做、卡在什么前提上。

现在的位置：训练跑到 44/100，硬件没到，检测链路和仿真环境已通，端侧部署的所有精度数字都还是 COCO 权重口径、等新权重训完要重测。

所有实测数字集中在 [`docs/benchmarks.md`](docs/benchmarks.md)，末尾单列了「没测过的」，别把没测的当测过的报。

## 全流程速查

从一台干净的 Windows 机器到板端能跑，共 10 步。每一步的完整命令、产出、验收标准见
[`docs/pipeline.md`](docs/pipeline.md)，那里是可以直接复制粘贴的版本。

| # | 干什么 | 跑这个 | 在哪跑 | 状态 |
|---|---|---|---|---|
| 1 | 装 Linux 环境（ROS2 + Gazebo + RKNN） | `bash scripts/00-bootstrap.sh` | WSL2 | ✅ |
| 2 | 装 GPU 训练环境（torch +cu130） | 见 [`docs/train-env.md`](docs/train-env.md) | Windows | ✅ |
| 3 | 下 VisDrone 训练集 1.44 GB | `python tools/dl_visdrone_train.py` | Windows | ✅ |
| 4 | 转 YOLO 格式（6471 + 548） | `python examples/visdrone2yolo.py` | Windows | ✅ |
| 5 | **域适配训练 100 代** | `python examples/train_visdrone.py --epochs 100 --batch 12` | Windows | ⏳ 进行中 |
| 6 | 重测精度三张表 | `python examples/bench_matrix.py` / `bench_tile.py` | Windows | ⬜ 等第 5 步 |
| 7 | 量化成 INT8 RKNN | `bash scripts/50-yolo-to-rknn.sh` | WSL2 | ✅ 旧权重 |
| 8 | ROS2 端到端检测 | `colcon build` + `bash scripts/90-demo-ui.sh` | WSL2 | ✅ |
| 9 | Gazebo 真实 3D 画面 | `bash scripts/t8-gz-world.sh` 等三条 | WSL2 | ✅ |
| 10 | 板端单帧延迟实测 | `bash scripts/60a-board-bench.sh` | 板子上 | ⬜ 等硬件 |

跑哪一步出问题，先看 [`docs/pipeline.md`](docs/pipeline.md) 的对应阶段，再看该阶段的专项文档（末尾有索引）。

## 文件怎么用

```
uav-rk3588-prep/
├── docs/
│   ├── pipeline.md            # ★ 全流程：每一步跑哪个脚本、产出什么、怎么验收
│   ├── rk3588-npu.md          # ONNX→RKNN→模拟器→板端 的完整链路、量化坑、该测哪些数字
│   ├── rk3588-deploy-traps.md # ★ 实测踩到的坑：规则崩溃/分数归零/边缘框掉分/QoS 拖慢/线程数
│   ├── infer-bench.md         # ★ 三个推理后端对比：谁更快、后处理占多少、onnxruntime 线程数坑
│   ├── ros2-uav.md            # ROS2 里做无人机视觉节点的架构、话题设计、SITL 路线
│   ├── sitl-setup.md          # ★ ArduPilot SITL 编译/启动全程 + 5 个坑（libcanard / 数据流 / 纹理方向）
│   ├── ros2-servo.md          # ★ 4 节点仿真架构：话题表、一键命令、5 个坑、真机替换对照
│   ├── results.md             # ★ 实测数据表：分辨率消融、小目标切片、ROS2 端到端、多目标巡检
│   ├── benchmarks.md          # ★ 所有实测数字集中在这里，标了权重版本与测量条件，末尾单列「没测过的」
│   ├── results/               # ★ 21 个实验产物原始 json + 出图 + 每个文件对应哪个指标的说明
│   ├── train-env.md           # Windows 原生 CUDA 训练环境（pypi 是 CPU 版、镜像源实测、max_det 截断）
│   ├── wsl2-env.md            # ★ 步骤 10：WSL2 替代 VMware，含 Gazebo 渲染崩溃与 llvmpipe 解法、四项验证
│   ├── board-workflow.md      # 上板当天的操作顺序与验收口径
│   ├── vm-snapshot/           # VM 环境快照（pip freeze / apt selections / bash history / ros2 pkg list）
│   └── one-pager.html/.pdf    # 一页对外材料：链路图 + 三张表 + 三条坑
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
├── pipeline/                  # ★ 视觉流水线：采集→推理→跟踪→预测→画框，每段可单独计时、单独替换
│   ├── run.py                 # 主程序，--infer 选后端，逐段输出 p50/p95
│   ├── infer.py               # 三个后端（ultralytics / onnx / rknn），接口统一 infer(bgr) -> list[Box]
│   ├── track.py               # ByteTrack 简化实现 + 8 维 Kalman + 轨迹线性外推预测
│   └── types.py               # Frame / Box / Track 数据结构
├── examples/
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
    ├── visdrone2yolo.py       # ★ VisDrone 标注 → YOLO txt（硬链接图片、保留 6 类、丢 tricycle）
    ├── train_visdrone.py      # ★ 域适配训练入口（--epochs / --batch / --workers / --name）
    ├── show_train_samples.py  # 抽训练图 + 画标注框，2 列拼图（看清目标到底多大）
    └── ros2_detector_node.py  # 调试入口（不 build 也能跑；实现来自 ros2_ws 的包）
└── tools/
    ├── README.md              # 这一层每个脚本干什么，archive 里是什么
    ├── dl_visdrone_train.py   # ★ 8 线程分段下载（断点续传 + 合并校验），绕开 GitHub 12 KB/s
    ├── bench_infer.py         # 三后端单帧耗时对比，拆出前向与后处理各占多少
    ├── probe_onnx.py          # 扫 onnxruntime 线程数与图优化档位，找最快配置
    ├── verify_onnx_equiv.py   # 验证换执行配置前后输出完全一致
    ├── watch_train.py         # tkinter 训练进度窗口（PowerShell 显示 tqdm 必乱码）
    ├── shot_window.py         # 只截目标窗口（按标题匹配 + 裁剪），不截整个桌面
    └── archive/               # 138 个环境搭建期的一次性脚本，只留作历史记录，不用读
```

**已经验证跑通的（截至 2027-01-01，无硬件）**：yolo11n → ONNX → 拆头 → RKNN INT8（完整测试集那次 4.98 MB；更早 18 张图的小样本是 4.69 MB，别混用）+ 三路精度比对 +
ROS2 端到端（`/detections` 正常发布，节点单帧 40–51 ms、端到端 38–76 ms）+ 分辨率消融（640 是最优点，降分辨率是灾难）+
小目标切片（整图 63.5% → 切片 90.6%）+ **泛化检验**（没参与调参的 48 张上召回 93.0%，只比 test40 低 2.9 pt）+
**视觉流水线**（跟踪 + 轨迹预测跑通，120 帧实测 infer p50 33 ms / track 0.9 ms / predict 0.3 ms）。
数字在 `docs/results.md` 与 `docs/infer-bench.md`，坑在 `docs/rk3588-deploy-traps.md`。

## 上板怎么跑（`ros2_ws`）

```bash
cd ros2_ws && colcon build --packages-select uav_detector && source install/setup.bash

# 开发机 / WSL2：ONNX + CPU
ros2 launch uav_detector detect.launch.py \
    model_path:=$HOME/Projects/smoke_rknn/yolo11n_640_split.onnx backend:=onnx

# 板子：INT8 RKNN + 2×2 切片（召回 63.5% → 90.6%，+27pt，耗时 3.6–4.2×，见 results.md）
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
**这组是 VM 时期的记录** —— 3.6 FPS 正对应上面说的 3 MB/s 带宽瓶颈；迁到 WSL2 后同一条链路 16.7 FPS。

**为什么 VM 时期帧率只有 1–4 Hz 而不是 10 Hz**：单帧 BGR 0.92 MB，虚拟机 loopback 的 DDS 有效吞吐约 3 MB/s，发布端被带宽卡住——这是虚拟机的天花板，不是检测能力（推理本身 37 ms/帧 ≈ 27 FPS）。**迁到 WSL2 后同一条链路跑到 16.7 FPS / 59.8 ms**（见步骤 5g）。上板后要么用 `image_transport` 的 compressed 插件，要么走 Fast DDS 共享内存，这条决定真机帧率上限。


仓库就在 Windows 的 `D:\Projects\uav-rk3588-prep`，WSL2 通过 `/mnt/d` 直通，**不用再传文件**——
Windows 侧改完，WSL 里立刻可见。然后：

```bash
cd /mnt/d/Projects/uav-rk3588-prep/scripts
bash 10-base.sh          # 约 3–5 分钟
bash verify_env.sh       # 先看还缺什么，别急着装大的
bash 20-ros2.sh          # 约 10–20 分钟（下载 1–2 GB）
bash 30-rknn.sh          # 约 5 分钟
bash verify_env.sh       # 再验一次
bash 40-sitl.sh          # 可选，30 分钟以上
```

每个脚本都可重复执行（先检查后安装，已装就跳过）。

## 进度表：按步骤排（已完成 5 步 + 6 项补强，后 3 步等硬件）

一张表看走到哪：

| 步骤 | 内容 | 状态 | 关键产出 |
|---|---|---|---|
| 1 | 环境 + 基线 | ✅ | ONNX 10.2 MB，CPU 单帧 28–43 ms |
| 2 | RKNN 转换 + 量化 | ⚠️ | INT8 4.98 MB / 精度 91.2%；逐层耗时模拟器不支持 |
| 3 | ROS2 检测节点 + bag 回放 | ✅ | 端到端 38–76 ms，respawn 生效 |
| 4 | SITL 单目标视觉伺服 | ✅ | 58 步 / 6 s 收敛，偏差 < 0.4 m |
| 5 | 4 节点 + 多目标巡访 | ✅ | 3 目标 10 s 内全部到达，路径 9.84 m |
| 5b | 逐帧 jsonl + 节点录包 + 一页材料 | ✅ | 20 帧 jsonl / bag 9.4 MB；A4 单页 PDF |
| 5c | 圆柱障碍避让（SITL 可验） | ✅ | 贴障余量 −1.44 m → **+1.11 m**，路径 1.79× |
| 5d | 真实无人机视角下限（VisDrone 548 张） | ✅ | 整图召回 **16.7%** → 2×2 30.0% → 3×3 37.2%；2×2 贵 3.96× |
| 5e | Gazebo 图像源（无 GPU 虚拟机） | ✅ | 软渲染 53.4% 实时率，`/camera` 10–12 Hz / 640×480，检测节点直连 |
| 5f | Windows 原生 CUDA 训练环境 | ✅ | 单帧 12.30 ms（GPU）vs 28–43 ms（VM CPU）；训练显存 0.83 GB，每代 23.8 s |
| 5g | WSL2 替代虚拟机 | ✅ | Gazebo 实时率 **99.62%**（VM 53.37%），`/camera` **25.8–29.4 Hz**（VM 10–12 Hz） |
| 5h | 域适配训练（VisDrone 6471 张） | ✅ | 100 代 / 119 分钟；**mAP50 39.89%**；整图召回 **16.7% → 51.4%**、2×2 切片 64.1% |
| 5i | 视觉流水线：推理 → 跟踪 → 预测 | ✅ | 120 帧实测 infer p50 33 ms / track 0.9 ms / predict 0.3 ms；后端可切 ultralytics / onnx / rknn |
| 5j | 可编程天气 + 相机真实效应 | ✅ | 六种预设，太阳高度角⇄光照方向双向换算（反算误差 0.005）；四类效应按真实成像链顺序施加 |
| 5k | 安全层（单向收敛） | ✅ | 谁都能发 `/uav/cmd_raw`，但飞控只听 safety_guard 出的 `/uav/cmd_safe`；限幅逻辑 7 条测试全过 |
| 5l | 单元测试 + CI | ✅ | 16 个用例不依赖模型/ROS2/GPU，0.41 s 跑完；Actions 查语法 + pytest + 文档图片引用 |
| 5m | 传感器真值：IMU / 里程计 / 深度相机 | ⚠️ | 已写进世界文件、`ign sdf -k` 通过；重启 Gazebo 后待验证出数 |
| 6 | RK3588 板端部署 | ⬜ | 等板子 |
| 7 | 真机联调 | ⬜ | 等飞机 |
| 8 | 性能标定 + 汇报 | ⬜ | 等前两步 |

> 状态：`✅` 已完成并有实测数字 ｜ `⚠️` 部分完成（写清差什么） ｜ `⬜` 需要硬件

## 步骤 1：环境 + 基线 ✅

- 跑完 `10-base.sh`、`20-ros2.sh`、`30-rknn.sh`，`verify_env.sh` 全绿。
- 装 `ultralytics`，下载 `yolo11n.pt`，导 ONNX（`opset=12`，`imgsz=640`），在 VM 上用 onnxruntime 跑单帧推理，**记录 FP32/CPU 延迟基线**。
- 验收：能说清「这个模型多大、单帧多少 ms、输入输出张量什么形状」。

```bash
cd /mnt/d/Projects/uav-rk3588-prep/scripts
bash 10-base.sh && bash 20-ros2.sh && bash 30-rknn.sh && bash verify_env.sh
```

导出 ONNX 与单帧计时（在 WSL2 里）：

```bash
python3 -m venv ~/venvs/yolo && ~/venvs/yolo/bin/pip install ultralytics onnx onnxruntime
~/venvs/yolo/bin/python -c "
from ultralytics import YOLO
m = YOLO('yolo11n.pt')
m.export(format='onnx', opset=12, imgsz=640)
"
~/venvs/yolo/bin/python examples/check_detector.py --weights yolo11n.onnx --loops 50
```

**已完成**：模型 5.4 MB（pt）/ 10.2 MB（ONNX），输入 `(1,3,640,640)` NCHW float32，
输出两个张量 `(1,4,8400)` 框 + `(1,80,8400)` 分数（拆头后），单帧 28–43 ms（CPU，含前后处理）。
详见 `docs/results.md`。

## 步骤 2：RK3588 NPU 链路（最出成果的一步）⚠️

- `pip install rknn-toolkit2`，装 `onnx2rknn.py` 跑通：ONNX → float RKNN → INT8 RKNN。
- 模拟器推理 + `eval_perf`，拿到**逐层耗时**，找出瓶颈层（通常是第一个 conv 或上采样）。
- 量化前后精度对比（用 20–50 张图做校准集，比 mAP 或至少比检测框 IoU）。
- 验收：一张表——FP32 ONNX vs float RKNN vs INT8 RKNN 的延迟/精度/模型体积，写进 `docs/results.md`。

```bash
cd /mnt/d/Projects/uav-rk3588-prep
# 一条命令跑完：权重 → ONNX(opset12) → 拆输出头 → RKNN 浮点 + INT8 → 三路精度比对
MODEL=yolo11n CALIB=/mnt/d/datasets/visdrone_yolo/images/train bash scripts/50-yolo-to-rknn.sh
```

只想单独转一次（已有 ONNX、只想换量化参数）：

```bash
~/venvs/rknn/bin/python examples/onnx2rknn.py --onnx ~/Projects/smoke_rknn/yolo11n_640_split.onnx \
    --calib /mnt/d/datasets/visdrone_yolo/images/train --platform rk3588 --out ./out
```

**已完成**：float RKNN（7.55 MB，召回与 ONNX 完全一致 95.9%）→ INT8（4.98 MB，91.2%）全跑通，
三行表已写进 `docs/results.md`；量化损失 −4.7 pt，校准集 40 张。
**⚠️ `eval_perf` 做不到**：Toolkit 2.5.0 模拟器直接拒绝
（`Not support in simulator environment, please set target in init_runtime`），
逐层耗时必须等板子。替代：`examples/ort_profile.py` 给出 CPU 侧算子占比
（Conv 53%、layout reorder 29%、检测头 DFL Transpose 单点 11.5 ms），方向可用、绝对值不可引用。

## 步骤 3：ROS2 封装 ✅

- `colcon` 建工作空间，把检测封装成节点：订阅 `sensor_msgs/Image`（或 `CompressedImage`），发布
  `vision_msgs/Detection2DArray` 或自定义 bbox 数组。
- 用一段公开视频转成 `rosbag2` 回放（`ros2 bag record` / `ros2 bag play`），验证端到端延迟。
- 验收：`ros2 topic hz` 能看到稳定输出；节点崩溃能自动重启（`respawn`）。

```bash
cd /mnt/d/Projects/uav-rk3588-prep/ros2_ws
colcon build --symlink-install && source install/setup.bash

# 起检测节点（ONNX + CPU，不用板子）
ros2 launch uav_detector detect.launch.py \
    model_path:=$HOME/Projects/smoke_rknn/yolo11n_640_split.onnx backend:=onnx

# 另开终端验输出
ros2 topic hz /detections

# 录一段包 → 回放验端到端延迟
bash ../scripts/70-bag-replay.sh
```

**已完成**：`ros2_ws/src/uav_detector` 包（`colcon build` + `ros2 launch` 通过，整图 40–51 ms / 20–25 FPS，
`/detections` 稳定发布）；`scripts/70-bag-replay.sh` 录制 + 回放闭环（29.9 MiB / 42 帧 / 11.57 s，
1× 回放端到端 38–76 ms）；`respawn=True` 实测杀掉节点 2 秒后自动拉起；
`scripts/91-demo-bag.sh` 一键三窗可视化。详见 `docs/results.md`「步骤 3 验收」。

## 步骤 4：仿真联调（可选但加分）✅

- 走 **ArduPilot SITL**（不用 Gazebo，8 GB 虚拟机才跑得动），`pymavlink` 直连，不依赖 MAVProxy/QGC。
- 检测结果接进「目标定位 → 期望速度」这一层：合成俯视画面 → YOLO → 反算地面坐标 → `SET_POSITION_TARGET_LOCAL_NED`。
- 验收：起飞到 20 m，从 (0,0) 自主飞向 (8,6) 的地面目标，**58 步 / 约 6 s 收敛**，目标稳定在画面中心 ±0.4 m。

![视觉伺服闭环](docs/assets/sitl_servo.png)

**✅ 已跑通**（2026-12-31）。卡了很久的 `modules/DroneCAN/libcanard` 子模块为空，
补一句 `git clone --depth 1 https://github.com/dronecan/libcanard.git` 就解决，编译只要 1 分半。
完整过程、5 个坑、复现命令见 `docs/sitl-setup.md`，结果与局限见 `docs/results.md`「步骤 4 」。

脚本三个，按顺序跑：

```bash
# 1. 连通性：能不能收到 HEARTBEAT
python3 examples/sitl_probe.py

# 2. 起飞 / 悬停 / 降落
python3 examples/sitl_fly.py --alt 20

# 3. 视觉伺服闭环：检测 → 反算地面坐标 → 发速度指令
python3 examples/sitl_vision_servo.py \
    --texture /mnt/d/datasets/bus.jpg \
    --model $HOME/Projects/smoke_rknn/yolo11n_640_split.onnx \
    --alt 20 --target 8,6
```

SITL 本体要先起着（tmux 守护，命令在 [`docs/sitl-setup.md`](docs/sitl-setup.md)）。

## 步骤 5：ROS2 多节点化 + 多目标巡检 ✅

步骤 4 是一条脚本从头写到尾，上不了真机（相机、飞控、日志搅在一个进程里）。这一步拆成 4 个节点，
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
路径 9.84 m / 94 个采样点（同配置重复跑 9.8–10.0 m），终点与最后目标偏差 < 0.5 m。

![多目标巡检轨迹](docs/assets/ros2_patrol.png)

运行时开两个窗就能看全：`rqt_image_view /detections/image`（看到的画面 + 绿框）和
`tail -f /tmp/sim.log | grep visual_servo`（机位、目标列表、`✓` 标记）。

![运行界面](docs/assets/ros2_run.png)

架构与话题表、5 个坑（按帧位姿对齐 / 出界追幻影 / 关联断链 / 假到达 / 孤儿节点）、
「怎么看界面」、真机替换对照表都在 `docs/ros2-servo.md`。

### 5b. 可回溯：逐帧 jsonl + 节点内录包 ✅

之前只有画面没有结构化日志，上板后出问题无法回溯。`detector_node` 加了四个参数：

| 参数 | 作用 | 默认 |
|---|---|---|
| `jsonl_path` | 每帧一行 JSON：时间戳、推理耗时、端到端延迟、图尺寸、每个框的类名/分数/四角坐标 | 空（不写） |
| `record_bag` | 节点自己起 `ros2 bag record`，退出时 SIGINT 让 `metadata.yaml` 落地 | `false` |
| `bag_dir` | 包目录，空则 `bags/run-<时间戳>` | 空 |
| `bag_topics` | 录哪些话题，逗号分隔 | 图像 + `/detections` |

```bash
ros2 run uav_detector detector_node --ros-args \
    -p model_path:=$HOME/Projects/smoke_rknn/yolo11n_640_split.onnx \
    -p jsonl_path:=/tmp/det.jsonl -p record_bag:=true -p bag_dir:=/tmp/bag-run
```

**实测**（`scripts/t5-verify.sh`，VM 上 10 Hz 喂 20 帧）：jsonl 21 行 / 16 KB（1 行 meta + 20 帧），
帧行样例 `"infer_ms":91.82,"latency_ms":296.7,"boxes":[{"c":77,"name":"teddy bear","s":0.7206,...}]`；
bag 落 9.4 MB，`/camera/image_raw` 17 条 + `/detections` 20 条，`metadata.yaml` 时长 10.24 s。
类名靠新增的 `coco_names.py`（80 类，越界返回 `cls_<id>` 不抛异常）。

![jsonl 与 bag 产物](docs/assets/step5_jsonl_bag.png)

**一页对外材料**：`docs/one-pager.pdf` —— A4 单页，链路图 + 四个 KPI + 三张表 + 三条坑 + 闭环。
这份 README 太长，一般没人会从头读到这儿，真要递给别人看的是那一页。源文件 `docs/one-pager.html`，
改完用 `msedge --headless --no-pdf-header-footer --print-to-pdf=docs/one-pager.pdf docs/one-pager.html` 重打。

### 5c. 圆柱障碍避让 ✅

之前是直线冲向目标，真机上必撞。现在有一条势场控制律：引力朝目标、靠近障碍时径向斥力、
再叠一个**切向分量**（正对障碍时引力和斥力精确抵消，没有切向就停在原地不动，这是势场法最经典的坑）。

```bash
# 障碍是竖直圆柱 "n,e,r"，俯视下等价平面圆
ros2 launch uav_sim sitl_demo.launch.py obstacles:="0,-3.0,1.5" avoid:=true
# 出对照轨迹：同一组障碍，关掉避让，直线穿过去
ros2 launch uav_sim sitl_demo.launch.py obstacles:="0,-3.0,1.5" avoid:=false
```

**实测**（SITL，障碍 (0,-3.0) r=1.5，目标 (0,-6.0)，只切换 `avoid`）：

| `avoid` | 最小贴障余量 | 路径 | 穿过圆柱 |
|---|---|---|---|
| `false` | −1.44 m | 6.09 m | 是 |
| `true` | **+1.11 m** | 10.9 m | 否 |

![两轮轨迹对比](docs/assets/step6_avoid_sitl.png)

加 `fixed_target:="n,e"` 可以绕过检测、直接飞一个固定坐标 —— 专门用来把「避让」变成唯一变量。
这个参数是被逼出来的：同一张纹理图靠 YOLO 反算的目标位置每轮差 3–8 m，
根因是 `visual_servo` 的初始高度被写成了 20 m（第一帧位姿到达前就通过了 `min_alt` 门限，
拿假设高度反算实际 1–5 m 的画面），已修。细节见 `docs/results.md`「步骤 6」。

调参不用开 SITL：`python3 examples/avoid_sim.py` 是控制律的纯数值复刻，1 秒跑完，用来扫 `k_rep` / 切向权重。

**走完这 5 步你手上应该有**：一张部署对比表、一个能跑的 ROS2 检测节点、一套可复现的脚本、
一条「检测 → 决策 → 控制」的闭环，外加一个多节点、能换硬件不改代码的仿真台架。
从「模型在 PC 上跑」到「模型落到板子上」，这条链路到这儿就算通了。

### 5d. 真实无人机视角的下限：16.7% ✅

前面所有召回（test40 95.9%、holdout 93.0%）都测在**自己拼的图**上：目标大、背景干净、每图 4 个框。
这一步换 VisDrone2019-DET val（548 张无人机俯拍图、37,182 个框、每图 67.9 个框、86.1% 是小目标），
把真实下限打出来 —— 同一个模型、同一个 640 输入，召回 **16.7%**。

| 口径 | 召回 | 命中率 | 检出框/图 | CPU 单帧 | 相对整图 |
|---|---|---|---|---|---|
| 整图 1×1 | **16.7%** | 78.7% | 14.4 | 32.7 ms（30.6 FPS） | 1.00× |
| 2×2 切片 | 30.0% | 69.4% | 29.3 | 129.4 ms（7.7 FPS） | 3.96× |
| 3×3 切片 | 37.2% | 62.1% | 40.7 | 285.7 ms（3.5 FPS） | 8.74× |

![切片密度 vs 召回 vs 耗时](docs/assets/visdrone_tile_curve.png)

三句话：

1. **16.7% 才是这套链路在无人机视角的真实水平**，95.9% 只对「目标大、每图 4 框」的图成立。对外别混着说。
2. 切片把召回抬到 37.2%，但斜率在掉（+13.3 → +7.2）而耗时是 8.7 倍；3×3 新增的 14,411 个检出里只有 53% 命中（整图是 78.7%），说明剩下 55% 的缺口不是分辨率能救的。
3. 端点侧就做 2×2（4 倍推理量），3×3 只留离线/关键帧。真要能用，得用 VisDrone train 微调 —— 本机 CPU 版 torch 训不动，等 GPU 或板子。

```bash
python3 examples/visdrone_to_refs.py                     # 标注 → refs.json + 难度统计
python3 examples/eval_recall.py --model ... --tile 2x2   # 整图 / 2x2 / 3x3 走同一个脚本
python3 examples/bench_tile.py --model ... --n 20        # 三档切片的真实耗时
```

### 5e. Gazebo：没有 GPU 也能出真 3D 图像 ✅

前面两条图像源都是"假"的（`ground_camera.py` 用 OpenCV 画俯视图、SITL 只给位姿）。
这一步装 Gazebo Fortress 并把真 3D 渲染的图像接进 ROS2 —— 在这台纯软件渲染
（`Accelerated: no`、OpenGL 4.3）的虚拟机上跑通了。

```bash
# server 和 gui 的渲染引擎都要指定，只给一边 = 3D 视图空白但实时率正常，最难查
ign gazebo -r --render-engine ogre2 --render-engine-gui ogre2 \
  ros2_ws/src/uav_sim/worlds/gz_uav_demo.sdf

# 另一终端：gz 的 /camera 桥进 ROS2（bridge 是独立包 ros-humble-ros-gz-bridge）
ros2 run ros_gz_bridge parameter_bridge /camera@sensor_msgs/msg/Image@ignition.msgs.Image

# 再接检测节点，喂 Gazebo 的相机而不是假图
ros2 run uav_detector detector_node --ros-args \
  -p model_path:=~/Projects/smoke_rknn/yolo11n_640_split.onnx -p image_topic:=/camera
```

实测：实时率 53.4%（仅 GUI）、`/camera` **10–12 Hz / 640×480**、接上 detector 后
78–127 ms 每帧、`/detections/image` 2.0 Hz。

![Gazebo 相机画面](docs/assets/step8_gz_camera.png)

**Gazebo 不能替代 SITL**：它给"真 3D 场景 + 图像"，SITL 给"真实飞控动力学 + MAVLink"。
现在的最佳用途是造一个能出图的世界、学 SDF 与传感器仿真，视觉伺服闭环继续走 SITL。

### 5f. Windows 原生 CUDA✅

虚拟机把链路跑通了，但**VMware 不把 CUDA 直通给 guest**，所以 VM 里永远训不了。
双系统会让人训练时进不了 Windows，WSL2 要开 Hyper-V 拖慢现有 VM —— 三条路都不通，
最后走 **Windows 原生 CUDA**：零重启、100% 性能、和游戏共存。

```powershell
# 关键：pypi 的 torch 是 CPU 版，必须从 CUDA 索引装带 +cuXXX 的轮子
# 且官方源会卡死（实测 0.33 MB/s、1550MB 处停住），走 SJTU 镜像直下 61 MB/s
curl.exe -L -o torch.whl "https://mirror.sjtu.edu.cn/pytorch-wheels/cu130/torch-2.14.1%2Bcu130-cp312-cp312-win_amd64.whl"
pip install torch.whl
```

实测（RTX 5060 Ti 8 GB / sm_120 / 驱动 621.47）：

| 项 | 数字 |
|---|---|
| 单帧推理（GPU FP32） | **12.30 ms**（81.3 FPS） |
| 单帧推理（VM 纯 CPU，对比） | 28–43 ms |
| 训练显存（batch 4 / 640） | **0.83 GB**（8 GB 的 10%） |
| 每代耗时（548 张） | 23.8 秒 |
| 3 代 mAP50 | 0.161 → 0.206 → 0.228 |

**最值得记的一句话**：桌面卡 12 ms vs RK3588 NPU 预期 10–30 ms，性能接近但功耗差 20 倍
—— 这就是边缘部署的全部理由。

![GPU 训练进行中](docs/assets/train_win_02_training.png)
![模型在 VisDrone 上的预测](docs/assets/step9_visdrone_pred.jpg)

完整版见 [`docs/train-env.md`](docs/train-env.md)（含六个坑：CPU 轮子、官方源卡死、
cu130 比 cu128 小 850 MB、版本天花板、别只信 `is_available()`、`max_det=300` 截断）。

### 5g. WSL2 替代虚拟机：Gazebo 快了一倍 ✅

虚拟机固定吃 7.7 GB 内存、文件要 scp、虚拟盘只剩 6.7 GB。换成 WSL2 后这些都解决了，
**唯一要验的是 Gazebo 能不能渲染**——第一次直接崩：

```
Ogre::UnimplementedException: in GL3PlusTextureGpu::copyTo
```

根因：Ogre-Next 需要 OpenGL 4.3+ 的 `glCopyImageSubData`，而 **WSLg 的 d3d12 后端只给 4.2**。
强制走 llvmpipe（OpenGL 4.5）就通了：

```bash
export LIBGL_ALWAYS_SOFTWARE=1 GALLIUM_DRIVER=llvmpipe
ign gazebo -r --render-engine ogre2 --render-engine-gui ogre2 \
  /mnt/d/Projects/uav-rk3588-prep/ros2_ws/src/uav_sim/worlds/gz_uav_demo.sdf
```

同一个世界文件、同样的双引擎参数，只换环境，实测：

| 项 | VMware | **WSL2** |
|---|---|---|
| Gazebo 实时率 | 53.37% | **99.62%** |
| `/camera` 频率 | 10–12 Hz | **25.8–29.4 Hz** |
| 内存 | 固定 7.7 GB | 按需几百 MB |
| 文件 | 要 scp | `/mnt/d` 直通 |

**为什么反而更快**：WSL2 的 CPU 是原生的，llvmpipe 软件渲染全速跑；VM 的 8 个 vCPU 是虚拟化的。
注意两个环境跑 Gazebo **都是纯 CPU 渲染**——GPU 直通在 WSL2 里确实开了（`nvidia-smi` 能看到
5060 Ti），但 OpenGL 走 d3d12 只有 4.2，Gazebo 吃不到。

![Gazebo 在 WSL2 里渲染](docs/assets/wsl_gz_03.jpg)
![相机画面经 ros_gz_bridge 到 ROS2](docs/assets/wsl_rqt_camera.jpg)

**删 VM 之前要补的四项，已全部验证完（2027-01-01）**：

| 项 | 结果 |
|---|---|
| **USB 直通**（`usbipd-win` 5.3.0） | `bind` 成功，`attach --wsl` 返回 `Device busy (exported)` —— 是设备层占用而非通信错误，说明链路通；WSL 侧 `usbip_core` + `vhci_hcd` 模块正常加载 |
| **编译 `uav_detector`** | `colcon build` 两包 **3.13 秒**完成，`ros2 pkg list` 可见 |
| **局域网 DDS** | Gazebo → bridge → detector → rqt 端到端跑通，**16.7 FPS** |
| **ArduPilot SITL** | 编译卡在 `DroneCAN` 递归子模块，暂时搁置；但 MAVLink 层已独立验证 —— 手工构造 v2 HEARTBEAT 帧走 UDP 回环，**5/5 帧成功、字节完全一致、往返 0.002–0.074 ms** |

**VMware 已于 2027-01-01 卸载**：`D:\VMware` 48.22 GB 全删（虚拟机 43.21 GB + Ubuntu ISO 4.44 GB + 程序文件），
注册表三个键清理，无残留服务 / 进程 / 虚拟网卡。D 盘从 285.5 GB 释放到 **333.1 GB**。
卸载后完整性复验脚本 [`tools/archive/wsl_verify_after_uninstall.sh`](tools/archive/wsl_verify_after_uninstall.sh)：

![卸载后完整性复验](docs/assets/vm_uninstalled_ok.jpg)

完整版见 [`docs/wsl2-env.md`](docs/wsl2-env.md)。

### 5h. 域适配训练：从 16.7% 抬到 51.4% ✅

前面所有精度数字（95.9%、16.7%）都是在**从没在 VisDrone 上训练过的 COCO 权重**上测的。
VisDrone 是 200 m 俯拍，目标平均 8×8 像素，640 输入经 stride 32 下采样后只剩 0.25 像素——物理上就检不出，
这是**域不匹配**，不是模型容量不够。所以下一步不是换模型、不是调参，是先让它见过这类图。

**数据准备**（三组命令，全部在 Windows 侧跑）：

```powershell
# 1. 下训练集 1.44 GB —— GitHub 直连只有 12 KB/s，脚本走加速代理 + 8 线程
python tools/dl_visdrone_train.py

# 2. 解压
python -c "import zipfile; zipfile.ZipFile(r'D:\datasets\VisDrone2019-DET-train.zip').extractall(r'D:\datasets\visdrone')"

# 3. 转 YOLO 格式
python examples/visdrone2yolo.py --src D:/datasets/visdrone/VisDrone2019-DET-train --out D:/datasets/visdrone_yolo --split train
python examples/visdrone2yolo.py --src D:/datasets/visdrone/VisDrone2019-DET-val --out D:/datasets/visdrone_yolo --split val
```

转换结果：train **6471 张 / 335,139 框**，val **548 张 / 37,182 框**——
后者正好等于之前评测用的参考框总数，说明转换逻辑可复现。图片走硬链接，不额外占盘。
只保留 COCO 里有对应概念的 6 类，`tricycle` / `awning-tricycle` / `others` 丢弃：
硬塞进 car 会让模型学到矛盾标签。

**训练**：

```powershell
python examples/train_visdrone.py --epochs 100 --batch 12 --workers 2 --name full_b12_100e
```

batch 12 实测占 **2.28 GB** 显存（留 5.9 GB 给系统正常用），**10–11 it/s**，每代约 50 秒，100 代约 1.5–2 小时。

训练中的实时进度用 `python tools/watch_train.py` 看（tkinter 小窗，避免 PowerShell 的代码页把进度条打成乱码）：

![训练实时进度](docs/assets/train_progress.jpg)

或者直接在 VS Code 里打开日志文件 + 底部终端，一屏看到环境信息和脚本树：

![VS Code 里看训练](docs/assets/vscode_train.jpg)

**训完的结果**（100 代，总耗时 119 分钟，平均 71.4 s/代）：

| 指标 | 值 |
|---|---|
| **mAP50** | **39.89%** |
| mAP50-95 | 22.62% |
| Precision / Recall | 0.522 / 0.390 |
| 验证集 | 548 图 / 37,182 框 |

`model.val()` 独立跑了一遍复验，和训练日志第 100 代的 39.93% 对得上。
峰值在**第 87 代 40.30%**，80 代之后基本走平——再加代数收益很小。

![微调后的预测](docs/assets/val_predictions.jpg)

上排是 val 里检出最密的两张（152 / 113 框），下排是最疏的（各 3 框）。
**密集场景基本不漏，但会有把楼顶结构、广告牌认成 car 的误检**——
所以这个模型的短板是误检不是漏检，上机要靠提阈值或跟踪端多帧确认来压。

和微调前对比（同一套 `eval_recall.py`、同样的 conf 0.25 / IoU 0.5）：

| 口径 | COCO 权重 | 6 类微调 |
|---|---|---|
| 整图 640 | 16.7% | **51.4%**（3.1 倍） |
| 2×2 切片 | 30.0% | **64.1%** |
| 3×3 切片 | 37.2% | 65.2% |

一个值得记的判断：**换权重比堆切片划算**。微调后整图就有 51.4%，
比 COCO 权重堆到 3×3 切片的 37.2% 还高，而耗时只有 1/9。

还有一个反过来变差的：**3×3 切片在新权重上饱和了**。2×2 是 64.1%，3×3 只有 65.2%，
多 2.25 倍推理只换 1.1 个点——板端用 **2×2** 就够，别上 3×3。

**逐类表现不均**：car 的 mAP50 有 **78.3%**、召回 77.8%，但 bicycle 只有 **9.1%**、召回 10%。
person 召回 42%。所以"39.89%"这个总数是被 car 撑起来的，
对外要说清楚：**车能检、人一半、自行车不行**。

**接下来要做的**：这些数字已经全部落到 [`docs/results.md`](docs/results.md) 的「步骤 9」，
包括分辨率消融、INT8 量化损失（小目标上放大到 −14 pt）、以及一个把召回砍掉一半的
`max_det=50` 坑。

## 后面需要做的（步骤 6–8，全部等硬件）

前面 5 步的链路已经打通、基线也量出来了 —— 步骤 1–5e 在 VMware 里做，5g 迁到 WSL2 后重跑并加速。**现在卡在一个点上：没有板子、没有飞机。**
剩下三步的每一步都必须有硬件才能开始，但"要做什么、做到什么算完"现在就能写死，
这样硬件一到就不需要重新想，照着勾就行。

勾选框是给进度用的：做完了就打勾，GitHub 上能直接看到走到哪。

### 步骤 6：RK3588 板端部署 ⬜

前提：拿到板子（8 GB 优先）、TF 卡、读卡器、散热风扇、网线或 WiFi。

- [ ] 刷镜像（Ubuntu 20.04/22.04 for RK3588，带 NPU 驱动），能 SSH 上去
- [ ] `cat /sys/kernel/debug/rknpu/version` 确认 NPU 驱动 ≥ 0.9.2
- [ ] 装 `rknn_toolkit_lite2` 进**系统 python**（不要 venv），装 `opencv-python-headless`
- [ ] 把 `ros2_ws` 整个拷过去，`colcon build --packages-select uav_detector`
- [ ] 用 `backend:=rknn` 跑 `yolo11n_640_split_int8.rknn`，`ros2 topic hz /detections` 有输出
- [ ] **跑 `bash scripts/60a-board-bench.sh`**——一条命令测完四件事：单帧延迟（中位/均值/p95）、
      连续 1000 帧 FPS、跑完 SoC 温度与升温、2×2 切片 4 片推理耗时、单核 vs 三核对比
- [ ] 把脚本汇总出的那三行数字抄进 `docs/results.md` 的板端对比表（表已经留好空行）

**延迟基准脚本已经写好并在虚拟机上验证过**（`examples/bench_board.py` + `scripts/60a-board-bench.sh`）：
没板子时用 `--mock` 跑 CPU 替身，只验证脚本逻辑和输出格式，数字不能当板端数据引用。
下图是虚拟机里跑出来的样子（整图 vs 2×2 切片两种配置）：

![板端基准脚本在虚拟机上的 mock 运行](docs/assets/board_bench_mock.png)

能看出两件事：① 整图 28.6 ms 与历史上 `bench640.json` 的 28.3 ms 对得上，说明脚本的预处理/输入格式没写错；
② 切片 108.5 ms ÷ 整图 28.6 ms ≈ 3.8 倍，落在历史 3.6–4.2 倍的区间里，说明 4 片切的逻辑也对。
板子上把 `--mock` 去掉、`--model` 换成 `.rknn` 就是真数据。

**验收**：说得出「板端 INT8 单帧多少 ms、多少 FPS、和 VM 的 ONNX 差几倍、NPU 吃了几成」。
答不出来就还没做完——模拟器的延迟不能当板端数字用。

### 步骤 7：真机联调 ⬜

前提：无人机到手、USB 摄像头或 HDMI 采集卡、USB-TTL 串口模块。

- [ ] 相机标定（`camera_calibration`），拿到内参和畸变系数，存成 yaml
- [ ] `v4l2_camera` 出图，确认 `/camera/image_raw` 帧率和分辨率符合预期
- [ ] `mavros` 连飞控（`/dev/ttyUSB0`，57600 或 921600），`/mavros/state` 显示 connected
- [ ] 地面静置：检测 → 坐标反算 → 打印目标位置，人工量一次地面距离对一下误差
- [ ] 室内/操场低空悬停，验证速度指令能控住（先 `patrol:=false`，只追一个静态目标）
- [ ] 把 `ground_camera` 换成真实相机话题，其余节点不改，跑通视觉伺服
- [ ] 重调 `match_dist` / `confirm_hits` / `smooth` / `tol` 四个阈值（真机图像抖动模式和仿真完全不同）

**验收**：飞机能对着一个静止目标悬停并保持画面中心 ±1 m 以内，连续 30 s 不丢目标。

### 步骤 8：性能标定与汇报材料 ⬜

- [ ] 三张表补齐：**精度**（mAP/IoU，量化前后）、**延迟**（VM / 板端 / 端到端）、**功耗**（待机 / NPU 满载，要功率计）
- [ ] 写一页「为什么选 640 不降分辨率」「为什么 INT8 掉 4.7 点还能用」的结论
- [ ] 整理成汇报材料（已经有早期那版 10 页框架，换掉里面的估计值）

**验收**：任何一个数字被追问，都能说出它是怎么测出来的、机器是什么、什么条件下。

### 等硬件期间还能做的（不需要板子）

- [x] 把「上板第一天要量的数」写成一键脚本 `scripts/60a-board-bench.sh`（已在虚拟机上 `--mock` 验证逻辑，见步骤 6）
- [x] 换更难的测试集：从没参与过调参的 48 张（`holdout`）上召回 93.0%，比 `test40` 的 95.9% 只掉 2.9 pt
      ——**说明阈值没过拟合**；降到 conf 0.15 能到 98.3%，代价是误检 +32%（详见 `docs/results.md`）
- [ ] 把 `visual_servo` 的「追最近目标」换成**带避让的路径规划**（现在是直线冲过去，真机会撞）
- [ ] 加一个 `ros2 bag` 录制开关，把每次仿真的 `/detections` + `/uav/pose` 存下来，方便事后复盘

## 提需求清单

按「必需 → 加分」排：

1. **RK3588 板子**（8 GB 版优先，如 Orange Pi 5 Plus / Radxa Rock 5B / 官方 EVB）——
   4 GB 版跑 YOLO + 视频解码会很紧。**要一个能 SSH 的镜像和 NPU 驱动 ≥ 0.9.2**，
   到手先 `cat /sys/kernel/debug/rknpu/version` 验。
2. **USB 摄像头或 HDMI 采集卡**（能出 1080p30 即可）——真机验证必需，仿真 / Gazebo 的相机链路不算数。
3. **TF 卡 + 读卡器**（32 GB A2）——反复刷镜像离不开。
4. **USB-TTL 串口模块**（CH340/CP2102）——飞控 MAVLink 调试必备。
5. **功率计或 USB 电流表**（能测 5V/12V 电流）——「功耗」要报数字就必须有它，否则只能说「估计」。
6. **散热**：RK3588 满载 NPU 会到 70–80 ℃，没有风扇会降频，测出来的延迟全是假的。
7. 可选：**第二块板（RK3568）**——你之前问过能不能用 RK3568，能，但 NPU 算力只有 3588 的约 1/3
   （RK3568 0.8 TOPS vs RK3588 6 TOPS），跑 YOLO 只能算「能跑」，做实时 1080p 检测不够。
   建议：**主线用 RK3588，RK3568 留作低成本对照实验**。

## 数字怎么报

凡是拿出去讲的数字，都要能说清它是怎么测出来的、在哪台机器上、什么条件下。

- 「ONNX 10.2 MB → 浮点 RKNN 7.55 MB（召回 95.9% → 95.9%，零损失）→ INT8 4.98 MB（掉到 91.2%）」——这些是测过的。
- 板端单帧延迟——**还没测，等板子**。没测就说没测，比编一个好看的数强。
- 「ROS2 端到端 38–76 ms，其中推理占 40–51 ms，剩下的在图像传输和反序列化」——这是测过的。
  VM 上 loopback 的 DDS 吞吐约 3 MB/s 就是天花板，迁到 WSL2 后同链路 16.7 FPS / 59.8 ms。

**编数字是最亏的做法**：写的时候爽，被追问一次就全崩，而且前面所有测过的数字都会跟着不可信。
量化实际掉 4.7 个点，就别写成 1.2。

## 许可

自己用的资料，随便改。











