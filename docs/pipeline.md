# 全流程：每一步跑哪个脚本

这份文档只回答一件事：**每一步跑哪个脚本、产出什么、怎么验收**。
为什么这么做、踩过什么坑在各自的专项文档里（末尾有索引），这里只给入口。

所有命令都写成可以直接复制粘贴的形式。

---

## 0. 两条路径先分清

| 在哪跑 | 仓库路径 | 装了什么 |
|---|---|---|
| **Windows（PowerShell）** | `D:\Projects\uav-rk3588-prep` | 训练环境（torch +cu130、ultralytics）、VS Code |
| **WSL2（Ubuntu 22.04）** | `/mnt/d/Projects/uav-rk3588-prep` | ROS2 Humble、Gazebo Fortress、RKNN 量化、onnxruntime |

同一个仓库，两边看到的是同一份文件（`/mnt/d` 直通，不用传文件）。分工是：

- **训练在 Windows 跑** —— 只有那边吃得到 RTX 5060 Ti 的 CUDA
- **ROS2 / 量化 / 仿真在 WSL2 跑** —— RKNN Toolkit2 官方就只出 x86 Linux 版

---

## 阶段 A：搭环境（约 1 小时，不需要板子）

### A1. WSL2 里的 Linux 环境

一条命令装完基础 + ROS2 + RKNN：

```bash
cd /mnt/d/Projects/uav-rk3588-prep/scripts
bash 00-bootstrap.sh
```

想看清每一步在干什么，就分开跑：

```bash
bash 10-base.sh      # 编译链、cmake、python venv、交叉编译，约 3–5 分钟
bash 20-ros2.sh      # ROS2 Humble + 常用包，约 10–20 分钟
bash 30-rknn.sh      # RKNN-Toolkit2 + 量化依赖，约 5 分钟
bash verify_env.sh   # 逐项自检，缺什么直接列出来
```

**产出**：288 个 ROS2 包、`ign gazebo` 可执行、`rknn-toolkit2 2.5.0` 可导入
**验收**：`verify_env.sh` 全绿

![环境自检](assets/verify.png)

### A2. Windows 侧的 GPU 训练环境

镜像源的坑太多，不在这里展开，完整过程见 [`train-env.md`](train-env.md)。核心三条命令：

```powershell
python -m venv D:\Projects\.venvs\uav-train
D:\Projects\.venvs\uav-train\Scripts\pip install torch torchvision --index-url https://mirror.sjtu.edu.cn/pytorch-wheels/cu130
D:\Projects\.venvs\uav-train\Scripts\pip install ultralytics
```

**验收**（必须真跑一次矩阵乘，不能只信 `is_available()`）：

```powershell
D:\Projects\.venvs\uav-train\Scripts\python -c "import torch; print(torch.__version__, torch.cuda.is_available(), torch.cuda.get_device_capability(0))"
# 期望：2.14.1+cu130 True (12, 0)
```

---

## 阶段 B：准备数据（约 30 分钟）

### B1. 下 VisDrone 训练集（1.44 GB）

```powershell
D:\Projects\.venvs\uav-train\Scripts\python D:\Projects\uav-rk3588-prep\tools\dl_visdrone_train.py
```

8 线程分段下载，支持断点续传。直连 GitHub 实测只有 12 KB/s（要 30 小时），脚本走加速代理 + 8 路并行，实测 1.7–12 MB/s。

**产出**：`D:\datasets\VisDrone2019-DET-train.zip`（1,549,875,511 字节）
**验收**：脚本最后打印「大小校验通过」

### B2. 解压

```powershell
D:\Projects\.venvs\uav-train\Scripts\python -c "import zipfile; zipfile.ZipFile(r'D:\datasets\VisDrone2019-DET-train.zip').extractall(r'D:\datasets\visdrone')"
```

**产出**：`VisDrone2019-DET-train/{images,annotations}` 各 6471 个文件，另外包里还带了完整的 val 集

### B3. 转成 YOLO 格式

```powershell
# 训练集 6471 张
D:\Projects\.venvs\uav-train\Scripts\python D:\Projects\uav-rk3588-prep\examples\visdrone2yolo.py --src D:/datasets/visdrone/VisDrone2019-DET-train --out D:/datasets/visdrone_yolo --split train

# 验证集 548 张
D:\Projects\.venvs\uav-train\Scripts\python D:\Projects\uav-rk3588-prep\examples\visdrone2yolo.py --src D:/datasets/visdrone/VisDrone2019-DET-val --out D:/datasets/visdrone_yolo --split val
```

图片用**硬链接**，不额外占盘；只保留 COCO 里有对应概念的 6 类，`tricycle` / `awning-tricycle` / `others` 丢弃（硬塞进 car 会让模型学到矛盾标签）。

**产出**：
- `images/train` 6471 张 + `labels/train` 6471 个
- `images/val` 548 张 + `labels/val` 548 个
- `data.yaml` —— nc=6，train 指 6471、val 指 548

**验收**：train 有 **335,139** 个有效框、val 有 **37,182** 个。
后者正好等于之前评测用的参考框数，说明转换逻辑可复现。

---

## 阶段 C：训练（约 2 小时，吃 GPU）

```powershell
cd D:\Projects\uav-rk3588-prep
D:\Projects\.venvs\uav-train\Scripts\python examples\train_visdrone.py --epochs 100 --batch 12 --workers 2 --name full_b12_100e
```

**参数怎么定的**：batch 12 实测占 2.28 GB 显存，留 5.9 GB 给系统正常使用；100 代不早停（`patience=100`），保证结果可复现。

**看实时进度**（另开一个终端 tail，或者用自带的小窗）：

```powershell
Get-Content D:\Projects\uav-rk3588-prep\runs\train_full_b12.log -Wait -Tail 20
```

```powershell
D:\Projects\.venvs\uav-train\Scripts\python D:\Projects\uav-rk3588-prep\tools\watch_train.py
```

第二种是 tkinter 自绘窗口，进度条不会像 PowerShell 控制台那样因代码页变成乱码：

![训练实时进度](assets/train_progress.jpg)

也可以在 VS Code 里一屏看全 —— 左边脚本树、中间日志、底部终端：

![VS Code 里看训练](assets/vscode_train.jpg)

**产出**（都在 `runs/full_b12_100e/`）：
- `weights/best.pt` —— 最佳权重，后面所有步骤都用它
- `weights/last.pt`
- `results.png` —— loss 与 mAP 曲线
- `confusion_matrix.png` —— 混淆矩阵
- `val_batch0_pred.jpg` —— 验证集预测效果图

**验收**：`results.png` 里 mAP50 曲线收敛不抖；`confusion_matrix.png` 对角线占主导（如果 car 和 truck 互相串，说明类间混淆严重，要回头看标注）

> ⏳ 当前状态：训练进行中，训完在这一节补实际 mAP 数字。

---

## 阶段 D：用新权重重测精度（约 1.5 小时）

训练完**必须重测**——之前所有数字（16.7% / 30.0% / 37.2%）都是在没训过的 COCO 权重上测的，换了权重要重做。

这一步**跨两个环境，顺序不能反**：导出 ONNX 要在 Windows（那边才有 torch），
量化对比要在 WSL2（rknn-toolkit2 只装在 `~/venvs/rknn`）。
Windows 的 venv 里没有 rknn，`bench_matrix.py` 直接跑会 `ModuleNotFoundError: No module named 'rknn'`。

四小步，前两步在 Windows，后两步在 WSL2。

### D1. 导出多分辨率 ONNX + 基准 + 拼图（Windows，约 10 分钟）

```powershell
cd D:\Projects\uav-rk3588-prep
$PY = "D:\Projects\.venvs\uav-train\Scripts\python.exe"
& $PY examples\make_ref.py --weights runs\full_b12_100e\weights\best.pt --test D:\datasets\visdrone_yolo\images\val --out-dir runs\full_b12_100e\onnx --ref runs\full_b12_100e\refs.json --mosaic-dir D:\datasets\mosaic_eval --mosaic-groups 10
```

**产出**：`best_640.onnx` / `best_512.onnx` / `best_416.onnx` / `best_320.onnx`，
基准 `refs.json`（官方 predict 在 val 548 张上的框），拼图 `D:\datasets\mosaic_eval\`。

### D2. 每个分辨率拆输出头（Windows，约 1 分钟）

**`--nc 6` 必须传**——VisDrone 是 6 类不是 COCO 80 类，不传会因形状对不上直接退出。

```powershell
foreach ($s in 640,512,416,320) {
    & $PY examples\split_yolo_head.py --src "runs\full_b12_100e\onnx\best_$s.onnx" --nc 6
}
```

**产出**：`best_640_split.onnx` 等四个。这正是 `bench_matrix.py` 按名字去找的文件，
命名规则是 `{src.stem}_split.onnx`，不用手动改名。

### D3. 分辨率消融 + 整图/切片对比（WSL2，约 1 小时）

```bash
cd /mnt/d/Projects/uav-rk3588-prep
~/venvs/rknn/bin/python examples/bench_matrix.py \
    --onnx-dir /mnt/d/Projects/uav-rk3588-prep/runs/full_b12_100e/onnx \
    --stem best \
    --test /mnt/d/datasets/visdrone_yolo/images/val \
    --ref /mnt/d/Projects/uav-rk3588-prep/runs/full_b12_100e/refs.json \
    --calib /mnt/d/datasets/visdrone_yolo/images/train \
    --mosaic-meta /mnt/d/datasets/mosaic_eval/mosaic_meta.json \
    --out runs/full_b12_100e/bench.json
```

两个参数容易错：

- **`--stem` 要和导出前缀一致**，这里是 `best` 不是默认的 `yolo11n`，否则只会提示「缺 xxx_split.onnx，跳过」
- **`--calib` 传 train 目录就行**，脚本自己抽 `--calib-limit` 张（默认 40，实测 128 张不会更好）

**产出**：`bench.json` + 控制台三栏表
**验收**：640 还是不是最优点、切片增益还在不在

![分辨率与切片对比](assets/bench.png)

### D4. VisDrone 真实集上的三档切片曲线（WSL2，约 10 分钟）

```bash
~/venvs/rknn/bin/python examples/bench_tile.py \
    --model /mnt/d/Projects/uav-rk3588-prep/runs/full_b12_100e/onnx/best_640_split.onnx \
    --backend onnx \
    --test /mnt/d/datasets/visdrone_yolo/images/val \
    --n 40 \
    --out runs/full_b12_100e/bench_tile.json
```

**产出**：整图 1×1 / 2×2 / 3×3 三档的召回、命中率、单帧耗时
**验收**：对比训练前的 16.7% → 30.0% → 37.2%，看抬了多少个点

![三档切片曲线](assets/visdrone_tile_curve.png)

---

## 阶段 E：量化成 RKNN（约 20 分钟，在 WSL2 里）

一条命令跑完 权重 → ONNX(opset12) → 拆输出头 → RKNN INT8 → 三路验证：

```bash
cd /mnt/d/Projects/uav-rk3588-prep
MODEL=yolo11n CALIB=/mnt/d/datasets/visdrone_yolo/images/train bash scripts/50-yolo-to-rknn.sh

# 7b. 用新权重重测（前提：Windows 侧第 5 步已导出 ONNX 并拆好头）
~/venvs/rknn/bin/python examples/bench_matrix.py \
    --onnx-dir /mnt/d/Projects/uav-rk3588-prep/runs/full_b12_100e/onnx \
    --stem best \
    --test /mnt/d/datasets/visdrone_yolo/images/val \
    --ref /mnt/d/Projects/uav-rk3588-prep/runs/full_b12_100e/refs.json \
    --calib /mnt/d/datasets/visdrone_yolo/images/train \
    --mosaic-meta /mnt/d/datasets/mosaic_eval/mosaic_meta.json \
    --out runs/full_b12_100e/bench.json

~/venvs/rknn/bin/python examples/bench_tile.py \
    --model /mnt/d/Projects/uav-rk3588-prep/runs/full_b12_100e/onnx/best_640_split.onnx \
    --backend onnx \
    --test /mnt/d/datasets/visdrone_yolo/images/val \
    --n 40 \
    --out runs/full_b12_100e/bench_tile.json
```

**为什么中间要拆输出头**：YOLO11 单输出张量转 INT8 后框会全错，必须拆成「框」和「分数」两个张量分别量化（四个坑详见 [`rk3588-deploy-traps.md`](rk3588-deploy-traps.md)）。

**产出**：`yolo11n_640_split.onnx`、`yolo11n_640_int8.rknn`

**验收**：脚本最后打印 float 与 INT8 的召回对比

| 形态 | 召回 | 体积 | 说明 |
|---|---|---|---|
| ONNX FP32 | 95.9% | 10.2 MB | 基准参照 |
| RKNN 浮点 | 95.9% | 7.55 MB | 转换零损失 |
| RKNN INT8 | 91.2% | 4.98 MB | 量化代价 −4.7 pt |

> 上表是**旧权重**（COCO 预训练）的数字，训练完要整张重跑。

---

## 阶段 F：ROS2 端到端（约 30 分钟，在 WSL2 里）

### F1. 编译

```bash
cd /mnt/d/Projects/uav-rk3588-prep/ros2_ws
colcon build --symlink-install
source install/setup.bash
```

**验收**：`ros2 pkg list | grep uav_` 能看到 `uav_detector` 和 `uav_sim`

**一个必须记住的坑**：`colcon build` 用的 python 必须就是运行时那个。用系统 python 构建、又在 venv 里跑（或反过来），启动会直接 `ModuleNotFoundError: onnxruntime / rknnlite`。

### F2. 桌面演示（不依赖 Gazebo，用图片/视频当图像源）

```bash
bash scripts/90-demo-ui.sh
```

三个窗口对应流程三段：图像源（后台发图）、检测节点（终端打日志）、实时看板（画面叠帧率和框数）

```bash
bash scripts/90-demo-ui.sh stop                              # 收掉
SRC=/path/to/drone.mp4 RATE=10 bash scripts/90-demo-ui.sh    # 换素材
```

![一键演示看板](assets/ui_overview.png)

### F3. 接 Gazebo 的真实 3D 画面

三个终端依次跑：

```bash
bash scripts/t8-gz-world.sh    # 起 Gazebo 世界（软件渲染 + 双引擎）
bash scripts/t8-gz-bridge.sh   # /camera 桥进 ROS2
bash scripts/t8-gz-det.sh      # 接检测节点 + rqt 看画面
```

**必踩的坑**：Gazebo 世界里的相机话题是 **`/camera`**，不是 `/camera/image_raw`。桥接和检测节点都要改。

```bash
export LIBGL_ALWAYS_SOFTWARE=1 GALLIUM_DRIVER=llvmpipe   # WSL2 里跑 Gazebo 必须加，否则渲染秒崩
```

![Gazebo 渲染](assets/wsl_gz_03.jpg)
![相机画面到 ROS2](assets/wsl_rqt_camera.jpg)

---

## 阶段 G：仿真闭环（可选，约 1 小时）

### G1. 多目标巡检

```bash
ros2 launch uav_sim sitl_demo.launch.py \
    texture:=/mnt/d/datasets/bus.jpg \
    model_path:=$HOME/Projects/smoke_rknn/yolo11n_640_split.onnx \
    alt:=20.0 conf:=0.5 target_class:=bus,person
```

![多目标巡检轨迹](assets/ros2_patrol.png)

### G2. 障碍避让

```bash
# 开避让
ros2 launch uav_sim sitl_demo.launch.py obstacles:="0,-3.0,1.5" avoid:=true
# 关避让做对照（同一组障碍，直线穿过去）
ros2 launch uav_sim sitl_demo.launch.py obstacles:="0,-3.0,1.5" avoid:=false
```

调参不用开 SITL：`python3 examples/avoid_sim.py` 是控制律的纯数值复刻，1 秒跑完，用来扫 `k_rep` 和切向权重。

![视觉伺服闭环](assets/sitl_servo.png)

---

## 阶段 H：上板（等 RK3588 到货）

### H1. 上板第一天就量数

```bash
bash scripts/60a-board-bench.sh ~/models/yolo11n_640_int8.rknn ~/datasets/test40 1000
```

**产出**：单帧 ms / FPS / SoC 温度 / 频率 / 2×2 切片扛不扛得住
这是整条链路里唯一还缺的数字，其他都能在 PC 上测。

![板端基准脚本逻辑验证](assets/board_bench_mock.png)

### H2. 跑 ROS2 节点

```bash
pip3 install rknn_toolkit_lite2-*-cp*-linux_aarch64.whl --break-system-packages
ros2 launch uav_detector detect.launch.py \
    model_path:=~/models/yolo11n_640_int8.rknn backend:=rknn tile:=1
```

**注意**：`rknnlite` 装进**系统 python**，不要装 venv。

---

## 全流程命令清单（复制粘贴版）

### Windows 侧

```powershell
# 1. 下数据（1.44 GB，8 线程）
D:\Projects\.venvs\uav-train\Scripts\python D:\Projects\uav-rk3588-prep\tools\dl_visdrone_train.py

# 2. 解压
D:\Projects\.venvs\uav-train\Scripts\python -c "import zipfile; zipfile.ZipFile(r'D:\datasets\VisDrone2019-DET-train.zip').extractall(r'D:\datasets\visdrone')"

# 3. 转 YOLO 格式
cd D:\Projects\uav-rk3588-prep
D:\Projects\.venvs\uav-train\Scripts\python examples\visdrone2yolo.py --src D:/datasets/visdrone/VisDrone2019-DET-train --out D:/datasets/visdrone_yolo --split train
D:\Projects\.venvs\uav-train\Scripts\python examples\visdrone2yolo.py --src D:/datasets/visdrone/VisDrone2019-DET-val --out D:/datasets/visdrone_yolo --split val

# 4. 训练 100 代
D:\Projects\.venvs\uav-train\Scripts\python examples\train_visdrone.py --epochs 100 --batch 12 --workers 2 --name full_b12_100e

# 5. 重测精度（Windows 只做导出 + 拆头，量化对比在下面 WSL2 侧第 7 步）
$PY = "D:\Projects\.venvs\uav-train\Scripts\python.exe"
& $PY examples\make_ref.py --weights runs\full_b12_100e\weights\best.pt --test D:\datasets\visdrone_yolo\images\val --out-dir runs\full_b12_100e\onnx --ref runs\full_b12_100e\refs.json --mosaic-dir D:\datasets\mosaic_eval --mosaic-groups 10
foreach ($s in 640,512,416,320) { & $PY examples\split_yolo_head.py --src "runs\full_b12_100e\onnx\best_$s.onnx" --nc 6 }   # --nc 6 必须给，VisDrone 是 6 类
```

### WSL2 侧

```bash
cd /mnt/d/Projects/uav-rk3588-prep

# 6. 环境（首次，约 1 小时）
bash scripts/00-bootstrap.sh

# 7. 量化
MODEL=yolo11n CALIB=/mnt/d/datasets/visdrone_yolo/images/train bash scripts/50-yolo-to-rknn.sh

# 8. 编译 ROS2
cd ros2_ws && colcon build --symlink-install && source install/setup.bash && cd ..

# 9. 演示
bash scripts/90-demo-ui.sh
```

### 板子上

```bash
bash scripts/60a-board-bench.sh ~/models/yolo11n_640_int8.rknn ~/datasets/test40 1000
```

---

## 各步骤的详细文档在哪

| 想知道什么 | 看这个 |
|---|---|
| 训练环境每个镜像源的速度实测、踩过的坑 | [`train-env.md`](train-env.md) |
| WSL2 替代 VMware 全过程、Gazebo 渲染崩溃怎么修 | [`wsl2-env.md`](wsl2-env.md) |
| ONNX → RKNN 的四个坑（规则崩溃/分数归零/边缘框掉分/QoS） | [`rk3588-deploy-traps.md`](rk3588-deploy-traps.md) |
| 量化原理、该测哪些数字 | [`rk3588-npu.md`](rk3588-npu.md) |
| ROS2 节点架构、话题设计、SITL 路线 | [`ros2-uav.md`](ros2-uav.md) |
| 4 节点仿真架构、5 个坑、真机替换对照 | [`ros2-servo.md`](ros2-servo.md) |
| SITL 编译、启动全程、5 个坑 | [`sitl-setup.md`](sitl-setup.md) |
| 上板当天的操作顺序与验收口径 | [`board-workflow.md`](board-workflow.md) |
| **所有实测数字** | [`results.md`](results.md) |
