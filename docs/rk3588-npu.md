# RK3588 端侧部署链路：从 ONNX 到 NPU

这份文档只讲一件事：**一个训好的检测模型，怎么变成 RK3588 NPU 上能跑的东西，以及一路该记哪些数字。**
虚拟机（x86 Ubuntu）负责前半段——转换、量化、精度评估；板子负责后半段——真实延迟、功耗、稳定性。

## 0. 链路长什么样

```
PyTorch (.pt)
   │  ultralytics export format=onnx opset=12
   ▼
ONNX  ──────────►  rknn-toolkit2（x86 Ubuntu，VM 里就行）
   │                 config(mean/std/target_platform) → load_onnx → build(量化) → export_rknn
   ▼
RKNN (float 或 int8)
   │                 ① 模拟器推理：验精度、验能否转换（不需要板子）
   │                 ② 连板推理：init_runtime(target='rk3588')，经 adb 推到板子（需要板子）
   ▼
板端运行：rknn-toolkit-lite2（Python）或 RKNN C API / rknn_model_zoo 的 C++ demo
```

关键认知：**RK3588 的 NPU 只吃 RKNN，不吃 ONNX。** 所以「部署」这个动作的第一步永远是格式转换，
而转换工具链条（Toolkit2）官方就跑在 x86 Linux 上，这是标准做法。

## 1. 装环境

```bash
# 官方自 v2.2.0 起支持 pip 安装（v2.5.0 支持 Python 3.6–3.12；Ubuntu 22.04 自带 3.10，正好）
python3 -m venv ~/venvs/rknn
source ~/venvs/rknn/bin/activate
pip install --upgrade pip setuptools wheel
pip install rknn-toolkit2 onnx onnxruntime
python -c "from rknn.api import RKNN; print('rknn ok')"
```

装不上或依赖冲突时（numpy/onnx 版本打架是常态），走源码里的 requirements：

```bash
git clone -b v2.5.0 https://github.com/airockchip/rknn-toolkit2.git --depth 1
cd rknn-toolkit2/rknn-toolkit2/packages/x86_64
pip install -r requirements_cp310.txt          # 文件里的版本是配过的，别自己升级
pip install rknn_toolkit2-*-cp310-*manylinux2014_x86_64.whl
```

> **在虚拟机里装没问题**，但要注意：RKNN-Toolkit2 的模拟器是纯 CPU 实现，8 GB 内存跑 640×640 的
> YOLO 转换够用；转换大模型时 `MEMORY` 会吃到 2–3 GB。

## 2. 转换：最小可用脚本

```bash
python examples/onnx2rknn.py --onnx yolo11n.onnx --out yolo11n_rk3588.rknn \
    --platform rk3588 --calib calib.txt --sim
```

`examples/onnx2rknn.py` 做了四件事：`config` → `load_onnx` → `build(量化)` → `export_rknn`，
然后（加 `--sim` 时）在模拟器里跑一遍推理并打印耗时。

几个参数必须搞对，否则后面全是玄学：

| 参数 | 取值 | 为什么 |
|---|---|---|
| `target_platform` | `rk3588` | 写错平台（如 rk3568）转换能过但板上加载失败 |
| `mean_values` / `std_values` | YOLO 用 `[[0,0,0]]` / `[[255,255,255]]` | 若在模型外做了归一化，这里就要空着，**不能两头都归一化** |
| `quantized_dtype` | `asymmetric_quantized-8` | RKNN 目前只有非对称 int8 |
| 校准集 `dataset.txt` | 20–100 张真实场景图，一行一个路径 | 决定量化误差上限；用训练集的图会虚高 |

YOLO 导 ONNX 时用 `opset=12`（RKNN 对 12 的支持最稳），并且**固定输入尺寸**：

```bash
yolo export model=yolo11n.pt format=onnx opset=12 imgsz=640 simplify=True
```

## 3. 模拟器能验什么、不能验什么

| | 模拟器（VM 里） | 连板（板子到手后） |
|---|---|---|
| 能否转换成功、报什么错 | ✅ 完全等价 | — |
| 量化后精度掉多少 | ✅ 可信（同一套量化算法） | ✅ 更真实（含驱动差异） |
| 算子被切到 CPU 了没 | ✅ 看 log 和 `eval_perf` 的算子列表 | ✅ |
| **真实延迟** | ❌ 是 CPU 模拟，数值无意义 | ✅ 这才是能写进简历的数字 |
| **功耗 / 内存峰值** | ❌ | ✅（`eval_memory` + 功率计） |

所以步骤 2 的产出应该是「精度对比表 + 转换是否成功 + 算子切分情况」，
**延迟那栏写「待板端实测」，别拿模拟器数字充数**——面试官一问就露。

## 4. 量化常见坑（按踩到概率排序）

1. **第一个 conv 被切到 CPU**：RKNN 对输入 layout 敏感。解决办法是让输入直接是 NHWC 友好形式，
   或用 `rknn.config(optimization_level=3)` 让图优化更激进。看 `build` 日志里的
   `The 1st conv layer is converted to ...`。
2. **DFL / 检测头输出对不上**：YOLOv8/v11 的 `Detect` 头里有 DFL 和 concat，量化误差集中在这里。
   先确认 ONNX 输出是「已经 decode 好的 bbox」还是「原始三个头」，两者后处理完全不同。
3. **量化后 mAP 掉十几个点**：几乎一定是校准集不对（用了 resize 后没归一化的图、或 BGR/RGB 弄反）。
   排查顺序：mean/std → RGB2BGR → 校准集是否覆盖场景。
4. **`E build: Unsupport op`**：先在 onnxsim 里简化，或换 opset；RKNN 2.5 已经支持大部分算子，
   实在不行用 `custom op`（能跑但会掉到 CPU）。
5. **板端 `rknn_init` 失败**：多为 NPU 驱动版本低于 toolkit 版本。板端查
   `cat /sys/kernel/debug/rknpu/version`，建议 ≥ 0.9.2。

## 5. 该记录的数字（这张表决定项目含金量）

| 模型 | 精度（mAP50 / 或检测框 IoU） | 延迟 | 体积 | 备注 |
|---|---|---|---|---|
| PyTorch fp32 (GPU) | 基线 | — | — | 训练侧 |
| ONNX fp32 (CPU) | 同基线 | | | 转换正确性锚点 |
| RKNN float | | 模拟器不算 | | 只验能不能转 |
| RKNN int8 | | **板端 ms** | | 论文/简历就报这行 |

再加两列才有说服力：**功耗（W）**、**帧率（FPS，端到端含前后处理）**。
端到端要包含：相机取流 → resize/归一化 → NPU 推理 → 后处理（NMS）→ 发布。
很多人只报 NPU 推理那一段，实际端到端慢 3–5 倍。

## 6. 板子到了之后的第一小时

```bash
# 1) 确认 NPU 驱动在
cat /sys/kernel/debug/rknpu/version            # 期望 v0.9.2+
# 2) 确认 python 与 lite2
python3 -c "from rknnlite.api import RKNNLite; print('lite2 ok')"
# 3) 把 rknn 文件拷上去，跑一个最小推理
scp model.rknn orangepi@<board-ip>:~/
# 4) 用官方 model_zoo 的 C++ demo 测「真实」延迟（Python 版会被解释器拖慢）
```

> 为什么强调 C++ demo：Python 版 `rknnlite` 的推理循环里 GIL 和 numpy 转换会吃掉 30–50% 时间，
> 拿它报延迟会低估性能；刷精度用 Python，报延迟用 C++。

## 7. 和 SNN 主线的接口

`snn-jepa` 那边的模型是「脉冲 + 事件相机」，短期上不了 RK3588（NPU 不支持 SNN 的时间步展开）。
可行的桥接方式是**两件事分开做、口径统一**：

- 主线论文：占位测 SNN 的 SOPs / 能耗（45 nm 口径，`eval/energy.py` 已有）。
- 部署线：RGB 检测模型落 RK3588，拿到**真实 ms / W**，作为「同等任务下 ANN 的实测成本」基线。

将来若要报「SNN 比 ANN 省多少」，有一个实测的 ANN 数字比纯估算有说服力得多。
这条也是论文审稿人最爱问的：「你的能耗是算出来的还是测出来的？」

