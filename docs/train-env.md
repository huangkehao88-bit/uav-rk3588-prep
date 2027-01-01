# 步骤 9：Windows 原生 CUDA 训练环境

> README 里编号 **5f**。目标是一句话：**训练的时候还能在 Windows 里玩游戏**。

## 1. 先说为什么排除另外三条路

| 方案 | 为什么不行 |
|---|---|
| **双系统** | 训练时人进不了 Windows，玩游戏直接不可能。用户的硬约束，一票否决 |
| **WSL2** | 要开 Hyper-V，会拖慢机器上现成的 VMware 虚拟机；GPU 直通还多一层开销 |
| **VMware 虚拟机** | **VMware 不把 CUDA 直通给 guest**，VM 里 `torch.cuda.is_available()` 永远是 False。这是物理限制，不是配置问题 |
| **Windows 原生**（选它） | 零重启、零风险、100% 性能、和游戏共存 |

这三条里，只有 VM 是"技术上不可能"，另外两条是"代价不值得"。

## 2. 硬件与驱动

| 项 | 值 |
|---|---|
| GPU | NVIDIA GeForce RTX 5060 Ti，**8 GB**，Blackwell 架构 **sm_120** |
| 驱动 | 621.47，`CUDA UMD Version: 13.5` |
| CPU / 内存 | i5-14600KF（14 核 20 线程，**无核显**）/ 32 GB |
| 系统 | Windows 11 (NT 10.0.26300.0) |

sm_120 是 Blackwell 的算力代号，**必须 cu128 以上**的轮子才有内核，老的 cu118/cu121 装上去 `is_available()` 是 True 但一跑就崩。

## 3. 装了什么

| 组件 | 版本 | 位置 / 来源 |
|---|---|---|
| Python | 3.12.10 | `winget install Python.Python.3.12 --scope user` |
| venv | — | `D:\Projects\.venvs\uav-train` |
| torch | **2.14.1+cu130** | SJTU 镜像直下 wheel |
| torchvision | **0.29.1+cu130** | 同上 |
| ultralytics | 8.4.268 | 阿里云 pypi 镜像 |

## 4. 踩过的六个坑（每条都值得记）

**① pypi 上的 torch 是 CPU 版。**
`pip install torch` 装出来是 `2.16.0+cpu`，`torch.version.cuda` 是 `None`。要 CUDA 必须装带 `+cuXXX` 后缀的变体。

**② `pip install --index-url https://download.pytorch.org/whl/cu128` 会在中途卡死。**
实测官方源 **0.33 MB/s**，而且下到 **1550 MB / 2753 MB 处完全停住**（20 秒零增长）。
同一时刻测三个源：

| 源 | 速度 |
|---|---|
| `mirror.sjtu.edu.cn/pytorch-wheels/` | **61.05 MB/s** |
| `mirrors.aliyun.com/pytorch-wheels/` | 21.63 MB/s |
| `download.pytorch.org` | 0.33 MB/s |

**结论：不要喂 pip 官方索引，直接 curl 下 wheel 再本地装。** 1.9 GB 从 SJTU 下只花 28 秒。

**③ cu130 的轮子比 cu128 小 850 MB。**
`torch-2.14.1+cu130` = **1898 MB**，`torch-2.11.0+cu128` = **2753 MB**。驱动 621.47 支持 CUDA 13.5，没有理由选老的。

**④ 版本天花板不一样，别对不上。**

| 索引 | torch 最高 | torchvision 最高 |
|---|---|---|
| cu128 | 2.11.0 | 0.26.0 |
| **cu130** | **2.14.1** | **0.29.1** |

pypi 上有 torch 2.16.0，但**没有对应的 CUDA 轮子**——CUDA 索引的版本永远落后 pypi 一截。装之前先拉目录页看清楚，别凭 pypi 的版本号去点。

**⑤ 别只信 `torch.cuda.is_available()`。**
它返回 True 只代表"看到卡了"，不代表"这张卡有编译好的内核"。必须真跑一次矩阵乘，看有没有 `no kernel image is available` 的报错：

```python
a = torch.randn(2000, 2000, device='cuda'); b = a @ a; torch.cuda.synchronize()
```

**⑥ VisDrone 有图含 317 个目标，默认 `max_det=300` 会截断。**
训练时报 `WARNING Dataset images contain up to 317 objects ... but max_det=300`，这会压低验证指标。已在 `examples/train_visdrone.py` 里改成 `max_det=500`。

## 5. 实测数字

### 环境验证

```
torch        : 2.14.1+cu130
CUDA 编译版  : 13.0
可用         : True
卡           : NVIDIA GeForce RTX 5060 Ti
算力         : sm_120
显存         : 7.9 GB
矩阵乘测试   : 2000x2000 单次 8.51 ms
```

### 单帧推理（对比 VM 的纯 CPU）

| 环境 | 单帧 | FPS | 显存 |
|---|---|---|---|
| **Windows 原生 GPU（FP32）** | **12.30 ms** | 81.3 | 0.07 GB |
| Windows 原生 GPU（FP16） | 17.70 ms | 56.5 | 0.07 GB |
| VM 纯 CPU（ONNX Runtime，8 vCPU） | 28–43 ms | 23–36 | — |

只快 2.3–3.5 倍，不像想象中夸张——因为 yolo11n 本来就小。**FP16 反而更慢**，纯卷积网络在 5060 Ti 上走 FP16 会多一层 cast，不如开 FP32。

这个对比最有价值的一句话是：**桌面卡 12 ms vs RK3588 NPU 预期 10–30 ms，性能接近，但功耗差 20 倍。** 这正是"为什么要做边缘部署"的全部理由。

### 训练

| 项 | 数字 |
|---|---|
| 数据 | 548 张 VisDrone val（转 YOLO，6 类） |
| batch / imgsz | 4 / 640 |
| **显存占用** | **0.83 GB**（8 GB 的 10%） |
| 速度 | 6.31 it/s，每代 137 迭代 |
| **每代耗时** | **23.8 秒** |
| 3 代总耗时 | 71.3 秒 |

mAP50 随代次变化：**0.161 → 0.206 → 0.228**（3 代只是验证链路能通，不是精度结论）。

### 换算

- 完整 VisDrone train（6471 张）× 100 代 ≈ **7.8 小时**，可以睡前挂上、早上看
- 显存只占 0.83 GB → batch 可以拉到 16–24；但 CS2 会吃 6.9 GB 显存，**边训练边打游戏要把画质调低**，或者训练时只跑小 batch

## 6. 怎么用

```powershell
# 冒烟：3 代验证链路
& D:\Projects\.venvs\uav-train\Scripts\python.exe examples\train_visdrone.py --epochs 3 --batch 4 --name smoke_b4

# 正式：100 代
& D:\Projects\.venvs\uav-train\Scripts\python.exe examples\train_visdrone.py --epochs 100 --batch 16 --name full_b16

# 只探显存，几秒出结果，用来挑 batch
& D:\Projects\.venvs\uav-train\Scripts\python.exe examples\train_visdrone.py --probe 8 16 24
```

产物在 `runs/<name>/`：`best.pt`（5.35 MB）、`results.csv`、混淆矩阵、PR 曲线、`val_batch0_pred.jpg`（预测可视化）。

## 7. 还没做的

- **完整 VisDrone train 集（6471 张）还没下载**，现在 `images/train` 里只有 548 张 val 硬链接，`data.yaml` 的 `val` 临时指向它——只能做冒烟，不能出正式精度
- **INT8 在 VisDrone 上的召回仍然缺数字**，要等 RK3588 板子（PC 上 `rknn.api.RKNN` 的 `init_runtime()` 返回非 0）
- 训练完了要接回 `uav_detector` 节点的话，**6 类 vs COCO 80 类的 names 对不上**，得给节点加 `names` 参数
