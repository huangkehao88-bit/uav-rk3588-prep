# 实验原始数据

这个目录存放各个阶段跑出来的**原始测量记录**，不是手写的结论。README 和 `docs/results.md` 里出现的每个数字，都应该能在这里找到对应文件。

大模型文件（`.onnx` / `.rknn` / `.pt`）不放进仓库，需要时用 `scripts/50-yolo-to-rknn.sh` 重新导出；本地完整副本在 `models/smoke_rknn_full/`。

---

## 文件清单

| 文件 | 内容 |
|---|---|
| `bench.json` / `bench.md` | 640 输入下的 ONNX CPU 单帧耗时（28–43 ms 那组） |
| `bench640.json` / `bench640.md` | 640 分辨率专项复测 |
| `bench_tile.json` | 切片推理耗时（2×2 / 3×3） |
| `verify640.json` / `verify640.md` | 640 精度校验，召回 95.9% 的出处 |
| `visdrone_val_onnx.json` | VisDrone val 548 张整图推理的逐图结果 |
| `visdrone_val_onnx_tile2.json` | 同上，2×2 切片 |
| `visdrone_val_onnx_tile3.json` | 同上，3×3 切片 |
| `visdrone_val_stats.json` | 上面三份的汇总：16.7% → 30.0% → 37.2% |
| `visdrone_tile_curve.png` | 切片粒度-召回曲线 |
| `calib_dataset.txt` | INT8 量化用的校准图清单 |
| `calib_bench.txt` | 校准过程日志 |
| `holdout_bench.json` / `holdout_conf15.json` / `holdout_refs.json` | 48 张泛化检验，置信度 0.15 下召回 93.0% 的出处 |
| `test40_recheck.json` | test40-hard 困难集复测 |
| `infer_bench.json` | 推理后端单帧耗时（ultralytics / onnx / rknn 三后端对比） |
| `ref.json` / `refs.json` | 参照框基准。**注意：`refs.json` 里存的是模型自己的输出，不是标注**（`make_ref.py` 用 `boxes_of(model, ...)` 生成）。所以由它算出来的"召回"是**转换一致率**，不是精度。要精度请看 `results.md` 里 `model.val()` 相对标注的那组数 |
| **以下为新权重（6 类微调）口径** | |
| `gt_refs.json` / `gt_stats.json` | **真标注**（37,182 框），由 `visdrone_to_refs.py` 从 VisDrone XML 转来。这是算"真实召回"该用的参照 |
| `gt_{640,512,416,320}_onnx.json` | 四档分辨率、ONNX 后端、**相对标注**的召回（51.4 / 45.2 / 38.7 / 30.7%） |
| `gt_tile{2x2,3x3}_onnx.json` | 切片召回（64.1 / 65.2%） |
| `bench_new_{640,512,416,320}.json` | 同四档的 ONNX vs RKNN 浮点 vs INT8 转换一致率与体积。**注意这里的"召回"是相对模型输出，不是相对标注** |

## 关键指标速查

> 下表第一行是**训练权重**口径（`runs/full_b12_100e`），其余全部是 **COCO 80 类预训练权重**口径。
> 两批数字不能混着引用。

| 项 | 数值 | 数据文件 |
|---|---|---|
| **VisDrone 6 类微调 mAP50** | **39.89%**（mAP50-95 22.62%） | `runs/full_b12_100e/results.csv` |
| **6 类微调整图召回（相对标注）** | **51.4%** | `gt_640_onnx.json` |
| **6 类微调 2×2 切片召回** | **64.1%** | `gt_tile2x2_onnx.json` |
| **6 类微调 INT8 量化损失** | 98.4% → 84.4%，**−14.0 pt** | `bench_new_640.json` |
| ONNX 640 CPU 单帧 | 28–43 ms | `bench.json` |
| 分辨率消融 640/512/416/320（COCO） | 召回 95.9 / 87.6 / 76.5 / 60.0% | `verify640.json` + 同批 bench |
| INT8 量化损失（COCO） | 95.9% → 91.2%，−4.7 pt | `calib_bench.txt` |
| VisDrone 548 张整图（COCO） | 召回 16.7%（微调后 51.4%） | `visdrone_val_onnx.json` |
| VisDrone 2×2 切片（COCO） | 召回 30.0% | `visdrone_val_onnx_tile2.json` |
| VisDrone 3×3 切片（COCO） | 召回 37.2% | `visdrone_val_onnx_tile3.json` |
| 48 张泛化检验 | 召回 93.0%（conf 0.15） | `holdout_conf15.json` |

## 复现方式

这些数据在早期 VMware 虚拟机里跑出来的，环境是 Ubuntu 22.04 + Python venv + onnxruntime CPU。

现在新环境（WSL2）里复现的命令：

```bash
# 1. 导出 ONNX（Windows 侧，需 ultralytics）
python -c "from ultralytics import YOLO; YOLO('yolo11n.pt').export(format='onnx', imgsz=640, opset=12)"

# 2. CPU 单帧耗时
python examples/bench_onnx.py --model models/smoke_rknn_full/yolo11n_640.onnx --n 200

# 3. VisDrone 召回（整图 / 2×2 / 3×3）
python examples/eval_visdrone.py --model models/smoke_rknn_full/yolo11n_640.onnx --tile 1
python examples/eval_visdrone.py --model models/smoke_rknn_full/yolo11n_640.onnx --tile 2
python examples/eval_visdrone.py --model models/smoke_rknn_full/yolo11n_640.onnx --tile 3
```

> 注：脚本名以仓库 `examples/` 下实际存在的为准；若与上表不一致，以目录里真实文件名为准。

## 关于 INT8

`yolo11n_640_int8.rknn` 的**量化本身**是在 PC 上完成的（RKNN-Toolkit2 支持 PC 端量化），但**精度实测**必须在 RK3588 上跑，因为 `rknn.init_runtime()` 在纯 PC 上返回非 0。所以 INT8 的召回数字（91.2%）来自早期 VM 环境里已完成的测量，本仓库当前没有在 PC 上重跑的路径——等板子到货后用 `examples/bench_board.py` 补。
