# 推理后端对比与 onnxruntime 线程数的坑

这份文档回答一个问题：**PC 端该用哪个后端跑推理，以及为什么不是"越快越好"那个。**

数据来自 `tools/bench_infer.py`，原始结果在 `docs/results/infer_bench.json`。

---

## 1. 三个后端，用途不同

| 后端 | 类 | 速度（i5-14600KF） | 用在哪 |
|---|---|---|---|
| Ultralytics | `pipeline.infer.UltralyticsInfer` | CPU 36 ms / GPU 16.6 ms | 调参、看效果、快速验证想法 |
| Onnx | `pipeline.infer.OnnxInfer` | 33 ms | **精度与链路基线** |
| Rknn | `pipeline.infer.RknnInfer` | 板端 NPU，待硬件 | 上板 |

跑流水线时用 `--infer` 选：

```bash
python -m pipeline.run --source <源> --infer onnx --model models/yolo11n_640.onnx
```

---

## 2. 为什么基线要用 Onnx 而不是更快的 Ultralytics

ultralytics 的 `predict()` 内部自有一套预处理和后处理：resize 方式、padding 填充值、归一化顺序、NMS 实现、类别处理，全部封装在库里面。

而板端 `RknnBackend` 走的是 `core.py` 里的 `letterbox()` + `postprocess_yolo()`——**另一套代码**。

于是会出现一个很麻烦的局面：

- PC 端拿 ultralytics 调 `conf` / `iou`、算出的召回率
- 上板换成 rknn，同一个模型同一个测试集，数字对不上

这时候你无法判断差的那几个点是**量化掉的**，还是**两边前后处理不一致**造成的。归因断了，整个量化评估就失去意义。

`OnnxInfer` 走的正是 `core.py` 里那一份 `letterbox + postprocess_yolo`。上板时只把网络前向从 onnxruntime 换成 rknnlite，其余一行不改。所以它给出的数字才是**可以和板端直接相减的**。

这就是为什么明明不快还要用它——换的不是速度，是可比性。

---

## 3. onnxruntime 默认线程数在这个 CPU 上是负优化

这是本次最大的发现，也是最容易踩的坑。踩坑细节同时记在
[`rk3588-deploy-traps.md` 坑 11](rk3588-deploy-traps.md#坑-11onnxruntime-默认线程数让推理慢一倍pc-端基线)，
那边是「症状 → 根因 → 检查手段」的写法，这边是完整数据。

模型是静态 shape `[1, 3, 640, 640]`，输入张量 float32。同一台机器、同一张输入，只改 `intra_op_num_threads`：

| intra_op 线程 | 前向均值 |
|---|---|
| **默认（不设，= 20 逻辑核）** | **58.4 ms** |
| 1 | 84.7 ms |
| 2 | 49.1 ms |
| 4 | 31.1 ms |
| **8** | **29.1 ms** |
| 20（显式开满） | 67.6 ms |

**8 线程最快，开满 20 线程反而退化到 67.6 ms，比 4 线程还慢一倍。**

原因：单个 640×640 卷积层的数据量喂不满 20 个线程，多出来的线程全在抢内存带宽，上下文切换和同步开销盖过了并行收益。这是典型的"核不是越多越好"。

图优化档位也有类似落差：

| 图优化等级 | 前向均值 |
|---|---|
| `ORT_DISABLE_ALL` | 55.9 ms |
| `ORT_ENABLE_BASIC` | 52.6 ms |
| `ORT_ENABLE_EXTENDED` | 42.1 ms |
| **`ORT_ENABLE_ALL`** | **34.6 ms** |

### 改法

`core.py` 的 `OnnxBackend` 现在默认自动取 `min(8, 逻辑核数 / 2)`，并把图优化开到 `ORT_ENABLE_ALL`：

```python
so = ort.SessionOptions()
so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
so.intra_op_num_threads = min(8, max(1, (os.cpu_count() or 4) // 2))
so.inter_op_num_threads = 1
```

需要覆盖时传 `num_threads`：

```python
OnnxBackend(path, 640, 0.35, 0.45, num_threads=4)
```

### 等价性验证

改执行配置只该影响速度，不能影响数值。`tools/verify_onnx_equiv.py` 拿新旧两种配置跑同一批图对比：

```
输出张量最大绝对差 : 0.000e+00
检测结果不一致的图 : 0 / 12
总检出框数         : 85
```

完全等价，可以放心用。

---

## 4. 后处理不是瓶颈，别再优化 NMS

之前怀疑 `postprocess_yolo` 里的纯 Python NMS 双重循环会拖慢，实测拆开看：

| 环节 | 均值 | 占比 |
|---|---|---|
| 网络前向 `sess.run` | 30.08 ms | 90.4% |
| 后处理（letterbox + NMS） | 3.19 ms | 9.6% |
| 合计 | 33.27 ms | 100% |

平均每帧只有 7 个框，NMS 的 O(n²) 在这个量级下几乎不花时间。

**结论：把 NMS 向量化最多省 3 ms，不值得做。** 真正的时间在卷积前向上，要快只能换硬件（GPU 或 NPU）。

这条也解释了为什么"换运行时/优化后处理"这条路走不通——瓶颈根本不在那里。

---

## 5. 上板的预期

PC 端的数字只作参考，不能直接外推到板端：

- CPU 前向 30 ms 是 x86 的成绩，三核 NPU 并行是另一种架构
- 上板后 `letterbox` 会用 RGA 硬件缩放，不再是 CPU 上的 `cv2.resize`
- 后处理 3 ms 在 A76 上会变大，因为单核性能弱于 i5

真正要报的板端数字，等 RK3588 到货后由 `--infer rknn` 跑出来再填。

---

## 6. 测量条件与误差

上面所有数字都是**在 100 代训练同时占用 CPU 和 GPU 的情况下测的**，所以存在波动。同一配置两轮测出的 ultralytics CPU 分别是 30.3 ms 和 36.1 ms，差 19%。

因此：

- **后端的相对快慢不要看小数点**，ONNX 和 ultralytics 在 CPU 上就是"持平"
- 需要写进文档或简历的精确数字，应该在机器空闲时重测
- `bench_infer.py --json` 会把时间戳一起写进结果文件，方便追溯测的是什么条件下的数
