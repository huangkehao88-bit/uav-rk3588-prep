#!/usr/bin/env python3
"""在 Windows 上用这块 RTX 5060 Ti 微调 yolo11n 到 VisDrone 6 类。

    # 冒烟：3 个 epoch、batch 4，只验证"能不能训、吃多少显存、多快"
    python examples/train_visdrone.py --epochs 3 --batch 4 --name smoke_b4

    # 正式：100 个 epoch、batch 8
    python examples/train_visdrone.py --epochs 100 --batch 8 --name full_b8

    # 只测显存上限，不真训（几秒出结果，用来挑 batch）
    python examples/train_visdrone.py --probe 4 8 12 16

为什么单独写这一个脚本而不直接敲 `yolo train`：
1. 要在训练前后打印**显存峰值**，这是"能不能边训边玩"的唯一硬指标；
2. 要让 batch / imgsz 可配，方便按显存反推能开多大；
3. 训练完自动报最佳权重路径和它的大小，方便下一步转 ONNX → RKNN。

注意：机器是单卡 8 GB，且用户训练时可能要玩游戏（CS2 就占 6+ GB）。
所以默认 batch=4，宁可慢一点也不要把显存吃满。
"""
from __future__ import annotations

import argparse
import time
from pathlib import Path


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="D:/datasets/visdrone_yolo/data.yaml")
    ap.add_argument("--model", default="yolo11n.pt", help="预训练权重，自动从 ultralytics 下载")
    ap.add_argument("--epochs", type=int, default=3)
    ap.add_argument("--batch", type=int, default=4)
    ap.add_argument("--imgsz", type=int, default=640)
    ap.add_argument("--device", default="0", help="0=第一块 GPU，cpu=强制 CPU")
    ap.add_argument("--workers", type=int, default=4, help="数据加载进程，别设太大抢 CPU")
    ap.add_argument("--name", default="visdrone_smoke")
    ap.add_argument("--project", default="D:/Projects/uav-rk3588-prep/runs")
    ap.add_argument("--probe", nargs="*", type=int, default=None,
                    help="只探测这些 batch 的显存占用，不训练")
    a = ap.parse_args()

    import torch
    from ultralytics import YOLO

    # ---------- 环境自检 ----------
    print("=" * 62)
    print(f"torch {torch.__version__}  |  CUDA 编译版本 {torch.version.cuda}")
    if not torch.cuda.is_available():
        print("!! CUDA 不可用，这次只能跑 CPU（检查是不是装了 +cpu 轮子）")
        print("=" * 62)
    else:
        i = 0
        name = torch.cuda.get_device_name(i)
        cap = torch.cuda.get_device_capability(i)
        total = torch.cuda.get_device_properties(i).total_memory / 1024**3
        print(f"GPU: {name}  算力 sm_{cap[0]}{cap[1]}  显存 {total:.1f} GB")
        free, used = torch.cuda.mem_get_info(i)
        print(f"当前显存：已用 {(total - free / 1024**3):.2f} GB / 空闲 {free / 1024**3:.2f} GB")
        print("=" * 62)

    if a.probe:
        # 只量显存：拿模型前向+反向跑一遍，看不同 batch 的峰值
        print("显存探测（不训练，只 forward+backward 一次）")
        model = YOLO(a.model)
        net = model.model.to("cuda").train()
        for b in a.probe:
            torch.cuda.empty_cache()
            torch.cuda.reset_peak_memory_stats()
            try:
                x = torch.rand(b, 3, a.imgsz, a.imgsz, device="cuda")
                out = net(x)
                # ultralytics 8.4 的 detect 头 forward 返回 dict（更早版本返回 list/tuple），
                # 三种都兼容，只取张量算 loss，纯估显存用
                if isinstance(out, dict):
                    tensors = [v for v in out.values() if torch.is_tensor(v)]
                elif isinstance(out, (list, tuple)):
                    tensors = [v for v in out if torch.is_tensor(v)]
                else:
                    tensors = [out] if torch.is_tensor(out) else []
                if not tensors:
                    print(f"  batch={b:<3} 输出里没有张量（{type(out).__name__}），跳过")
                    continue
                loss = sum(v.float().sum() for v in tensors)
                loss.backward()
                peak = torch.cuda.max_memory_allocated() / 1024**3
                print(f"  batch={b:<3} 峰值 {peak:.2f} GB")
                net.zero_grad(set_to_none=True)
            except torch.cuda.OutOfMemoryError:
                print(f"  batch={b:<3} 显存不足（OOM）")
                torch.cuda.empty_cache()
        return

    t0 = time.time()
    model = YOLO(a.model)
    model.train(
        data=a.data,
        epochs=a.epochs,
        batch=a.batch,
        imgsz=a.imgsz,
        device=a.device,
        workers=a.workers,
        project=a.project,
        name=a.name,
        exist_ok=True,
        pretrained=True,
        plots=True,
        verbose=True,
        # VisDrone 有图含 317 个目标，默认 max_det=300 会把框截掉，压低验证指标
        max_det=500,
        # 小数据集 / 冒烟训练时把缓存关掉，避免第一次就吃满内存
        cache=False,
    )
    dur = time.time() - t0

    if torch.cuda.is_available():
        peak = torch.cuda.max_memory_allocated() / 1024**3
        peak_res = torch.cuda.max_memory_reserved() / 1024**3
        print("=" * 62)
        print(f"显存峰值：分配 {peak:.2f} GB / 保留 {peak_res:.2f} GB（卡总共 8 GB）")
    print(f"总耗时 {dur / 60:.1f} 分钟（{a.epochs} epoch，batch {a.batch}，imgsz {a.imgsz}）")
    best = Path(a.project) / a.name / "weights" / "best.pt"
    if best.exists():
        print(f"最佳权重：{best}  ({best.stat().st_size / 1024**2:.1f} MB)")
        print("下一步：导出 ONNX → 转 RKNN（scripts/ 里已有链路）")
    print("=" * 62)


if __name__ == "__main__":
    main()
